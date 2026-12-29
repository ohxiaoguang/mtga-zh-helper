"""从 Steam 信息和外部资源清单确定版本，不从待备份文件推断原版哈希。"""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import time

from .inputs import LAYERS, identity, require
from .storage import directory, fingerprint, regular


def game_path(lab):
    return lab / "steamapps/common/MTGA"


def inventory(lab):
    game = directory(game_path(lab))
    downloads = game / "MTGA_Data/Downloads"
    raw = directory(downloads / "Raw")
    require(not os.path.lexists(lab / "running"), "模拟游戏正在运行")
    for folder in (downloads, raw):
        require(not any(p.name.endswith((".part", ".tmp", ".downloading")) for p in folder.iterdir()),
                "资源下载尚未完成")
    regular(game / "MTGA.app/Contents/Info.plist")
    regular(lab / "steamapps/appmanifest_2141910.acf")
    version = identity(game)
    return {**version, "game": str(game), "files": resource_files(game)}


def resource_files(game):
    """解析清单给出的资源基线，模拟事务与实机只读预检共用。"""
    downloads = directory(game / "MTGA_Data/Downloads")
    raw = directory(downloads / "Raw")
    assets = []
    for manifest in downloads.glob("Manifest_*.mtga"):
        regular(manifest)
        assets.extend(json.loads(manifest.read_bytes())["Assets"])
    files = {}
    for key, prefix in LAYERS.items():
        entries = [a for a in assets if a["Name"].startswith(prefix + "_")]
        paths = list(raw.glob(prefix + "_*.mtga"))
        require(len(entries) == len(paths) == 1, f"{prefix} 资源或清单不唯一")
        item, path = entries[0], paths[0]
        regular(path)
        require(path.name == item["Name"] and re.fullmatch(prefix + r"_[a-fA-F0-9]{32}\.mtga", path.name),
                "资源名不符合当前清单")
        require(not any(raw.glob(path.name + "-*")), f"{prefix} 存在 SQLite 旁文件")
        sha = base64.b64decode(item["sha256"], validate=True)
        require(len(sha) == 32 and type(item["Length"]) is int and item["Length"] > 0, "清单格式异常")
        files[key] = {"path": str(path), "bytes": item["Length"], "sha256": sha.hex()}
    return files


def paths(version):
    return {k: Path(version["files"][k]["path"]) for k in LAYERS}


def original_pair(version):
    return {k: version["files"][k]["sha256"] for k in LAYERS}


def stamp(version):
    return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            for s in map(regular, paths(version).values())]


def live_pair(lab, version):
    require(inventory(lab) == version, "游戏或资源版本变化，拒绝跨版本操作")
    before = stamp(version)
    pair = {k: fingerprint(p) for k, p in paths(version).items()}
    require(inventory(lab) == version and before == stamp(version), "校验期间游戏或资源状态变化")
    return pair


def stable(lab, version):
    before = stamp(version)
    time.sleep(0.05)  # 模拟库的短观察窗口，真实安装前还需要接入进程与下载状态。
    require(before == stamp(version) and inventory(lab) == version, "资源尚未稳定")


def check_space(lab, version, sources, need_backup):
    destinations = paths(version)
    volume = lab.stat().st_dev
    require(all(p.parent.stat().st_dev == volume for p in destinations.values()),
            "工作区与目标必须位于同一卷")
    sizes = [regular(p).st_size for p in destinations.values()]
    # 预留回滚时重建最大单文件的空间。纯净备份与事务历史均不自动淘汰。
    needed = sum(sizes) + max(sizes) + sum(regular(p).st_size for p in sources.values())
    if need_backup:
        needed += sum(sizes)
    require(shutil.disk_usage(lab).free >= needed + 16 * 1024**2, "可用空间不足，停止事务")
