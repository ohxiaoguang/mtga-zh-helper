"""离线复核两个外部 Raw 数据库。只输出结构统计，不读取 Player.log。"""
import argparse
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


def inspect(raw, prefix, asset):
    name = asset["Name"]
    candidates = list(raw.glob(prefix + "_*.mtga"))
    if len(candidates) != 1 or candidates[0].name != name or candidates[0].is_symlink():
        raise ValueError(f"{prefix} 缺失、存在多份、为链接或与清单不符")
    path = candidates[0]
    before = path.stat()
    if any(raw.glob(name + "-*")) or before.st_size != asset["Length"]:
        raise ValueError(f"{prefix} 存在临时文件或长度异常，请退出游戏并等待下载完成")
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(block)
    if digest.digest() != base64.b64decode(asset["sha256"], validate=True):
        raise ValueError(f"{prefix} 与本地清单哈希不同，不能作为纯净候选")
    print(name, before.st_size, digest.hexdigest())
    # 只对已退出游戏、无旁文件的静态快照使用 immutable，避免创建锁文件或 WAL。
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        checks = db.execute("PRAGMA integrity_check").fetchall()
        if checks != [("ok",)]:
            raise ValueError(f"{prefix} 完整性检查失败：{checks}")
        print("integrity_check = ok，表数", db.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0])
        if prefix == "Raw_CardDatabase":
            print("Cards 总数、FlavorTextId 为 0 的行数", db.execute(
                "SELECT count(*), sum(FlavorTextId=0) FROM Cards").fetchone())
            print("Formatted、日语行数、同键英语行数、同 LocId 英语 F1 行数")
            for row in db.execute("""
                SELECT j.Formatted, count(*), count(e.Loc), count(f.Loc)
                FROM Localizations_jaJP j
                LEFT JOIN Localizations_enUS e USING (LocId, Formatted)
                LEFT JOIN Localizations_enUS f ON f.LocId=j.LocId AND f.Formatted=1
                GROUP BY j.Formatted ORDER BY j.Formatted"""):
                print(*row)
        else:
            print("Loc 总数、英语空值数、日语空值数", db.execute("""
                SELECT count(*), sum(ifnull(enUS,'')=''), sum(ifnull(jaJP,'')='')
                FROM Loc""").fetchone())
    after = path.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (
            after.st_ino, after.st_size, after.st_mtime_ns) or any(raw.glob(name + "-*")):
        raise ValueError(f"{prefix} 检查期间发生变化，本次结果无效")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="已退出的游戏目录，包含 MTGA.app 和 MTGA_Data")
    downloads = parser.parse_args().game.resolve() / "MTGA_Data/Downloads"
    assets = []
    for manifest in downloads.glob("Manifest_*.mtga"):
        with manifest.open("rb") as stream:
            assets.extend(json.load(stream)["Assets"])
    for prefix in ("Raw_CardDatabase", "Raw_ClientLocalization"):
        entries = [x for x in assets if x["Name"].startswith(prefix + "_")]
        if len(entries) != 1:
            raise ValueError(f"{prefix} 清单记录数为 {len(entries)}，停止检查")
        inspect(downloads / "Raw", prefix, entries[0])


if __name__ == "__main__":
    main()
