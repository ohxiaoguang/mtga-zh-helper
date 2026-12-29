"""单变量字体实验。基线是已汉化的当前版本，备份不可替换。"""
import argparse
from collections import Counter
from contextlib import closing
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time

from .stage2.inputs import ROOT, require
from .stage2.install import OUTPUT
from .stage2.inventory import paths, resource_files
from .stage2.merge import check, readonly
from .stage2.safety import maintenance_lock, require_stopped, snapshot, steam_status
from .stage2.storage import copy_checked, directory, fingerprint, load, regular, save, sync_dir
from .stage2.volume import GAME, same_volume, transaction_parent

BUILD, VERSION = "27298173", "2026.66.20"
BASE = ROOT.parent / "font-experiments" / BUILD / VERSION
APP = GAME / "MTGA.app"
DATA = APP / "Contents/Resources/Data"
SHARED = DATA / "sharedassets0.assets"
SHASH = "ef6a264d13df5cd89e5a49ff7b3c1c00c71c5c76e2a840100e1163f308a8b0e3"
KEYS = ("Font_Default", "Font_Title")
LOG = Path.home() / "Library/Logs/Wizards Of The Coast/MTGA/Player.log"


def audit_sql(old, new, suffix="_CS"):
    with readonly(old) as a, readonly(new) as b:
        check(b, "ui")
        require(a.execute("SELECT * FROM sqlite_schema").fetchall() ==
                b.execute("SELECT * FROM sqlite_schema").fetchall(), "结构变化")
        sql = "SELECT * FROM Loc ORDER BY Key"
        col = [r[1] for r in a.execute("PRAGMA table_info(Loc)")].index("jaJP")
        found = set()
        for left, right in zip_longest(a.execute(sql), b.execute(sql)):
            require(left and right, "行数变化")
            row = list(left)
            if row[0] in KEYS:
                require(row[col] == row[0]+"_JP", "映射基线不符")
                row[col] = row[0]+suffix
                found.add(row[0])
            require(tuple(row) == right, "计划外变动")
        require(found == set(KEYS), "映射缺失")


def mapping(old, new, suffix="_CS"):
    require(suffix in ("_CS", ""), "未知映射方案")
    with old.open("rb") as src, new.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    with closing(sqlite3.connect(new)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        for key in KEYS:
            count = db.execute("UPDATE Loc SET jaJP=? WHERE Key=? AND jaJP=?",
                               (key+suffix, key, key+"_JP")).rowcount
            require(count == 1, "日语映射不唯一")
    audit_sql(old, new, suffix)


def generic_mapping(old, new):
    mapping(old, new, "")


def signature():
    result = subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", APP],
                            capture_output=True, text=True, timeout=60)
    return {"code": result.returncode, "detail": result.stderr.splitlines()[-2:]}


def stats():
    chars, fonts, errors = Counter(), Counter(), Counter()
    for line in LOG.open(errors="ignore"):
        if "character with Unicode" in line:
            match = re.search(r"Unicode value .?u([a-f0-9]{4,8})", line, re.I)
            if match and int(match[1],16) <= 0x10ffff:
                chars[chr(int(match[1],16))] += 1
            font = re.search(r"Font_[a-zA-Z0-9_]+", line)
            fonts[font[0] if font else "other"] += 1
        for term in ("CRC Mismatch", "Font_Default_CS", "Font_Title_CS", "Shader error",
                     "NullReferenceException", "Failed to load", "Crash!!!"):
            if term in line:
                errors[term] += 1
    return dict(mtime=LOG.stat().st_mtime, warnings=fonts.total(), distinct=len(chars),
                fonts=fonts, markers=errors, samples={s:sum(chars[c] for c in set(s))
                for s in ("首页","开始游戏","补充包","旅行陆行鸟")})


def prepare(folder, target, original, builder):
    old, new = folder/"original", folder/"candidate"
    if not folder.exists():
        require(fingerprint(target) == original, "基线未知，不可创建备份")
        folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory(folder.parent)
        with tempfile.TemporaryDirectory(dir=folder.parent) as work:
            tmp = Path(work)
            copy_checked(target, tmp/"original", original)
            builder(tmp/"original", tmp/"candidate")
            with (tmp/"candidate").open("rb") as f:
                os.fsync(f.fileno())
            save(tmp/"metadata.json", dict(build=BUILD, version=VERSION, target=str(target),
                 original=original, candidate=fingerprint(tmp/"candidate")))
            tmp.rename(folder)
            sync_dir(folder.parent)
    directory(folder)
    meta = load(folder/"metadata.json")
    require(meta == dict(build=BUILD, version=VERSION, target=str(target), original=original,
                         candidate=fingerprint(new)) and fingerprint(old) == original,
            "版本或副本损坏")
    return old, new, meta


def switch(folder, target, meta, action, guard):
    journal = folder/"pending.json"
    current = fingerprint(target)
    require(current in (meta["original"], meta["candidate"]), "未知目标，拒绝覆盖")
    if journal.exists():
        record = load(journal)
        require(record["meta"] == meta and action == "recover", "中断记录需先恢复")
        wanted = record["before"]
    elif action == "recover":
        return "idle"
    else:
        wanted = "original" if action == "restore" else "candidate"
        if current == meta[wanted]:
            return "unchanged"
        before = "candidate" if wanted == "original" else "original"
        save(journal, dict(meta=meta, before=before))
    stage = GAME.parent / ".mtga-cn-experiment.tmp"
    same_volume(target.parent, GAME.parent)
    if os.path.lexists(stage):
        require(action == "recover" and fingerprint(stage) in (meta["original"], meta["candidate"]),
                "临时文件异常，保留现场")
        require_stopped()
        stage.unlink()
    if current != meta[wanted]:
        copy_checked(folder/wanted, stage, meta[wanted], regular(target).st_mode & 0o777)
        guard()
        require(fingerprint(target) == current and fingerprint(stage) == meta[wanted], "目标变化")
        require_stopped()
        os.replace(stage, target)
        sync_dir(target.parent)
        sync_dir(GAME.parent)
    require(fingerprint(target) == meta[wanted], "替换后校验失败")
    journal.unlink()
    sync_dir(folder)
    return wanted


def run(action, dynamic=False, uniform=False, generic=False, w6=False, verified=False):
    require(not verified or (dynamic and not (uniform or generic or w6)), "仅允许已验证的动态字体")
    suffix = "" if generic else "_CS"
    from .font_uniform import RESOURCE_HASH, DYNAMIC_HASH
    with maintenance_lock() as lock:
        require_stopped()
        steam = steam_status(GAME)
        require((steam["build"],steam["version"]) == (BUILD, VERSION), "版本变化")
        if action != "recover":
            transaction_parent(GAME)
        initial = snapshot(GAME)
        files = resource_files(GAME)
        pair = paths({"files":files})
        resources = DATA/"resources.assets"
        if w6:
            from .font_dynamic import build_w6 as builder, generate_w6 as generate
            target, folder, baseline = SHARED, BASE/"weight-w6", DYNAMIC_HASH
            other, other_hash = pair["ui"], OUTPUT["ui"]
            require(not any((BASE/k/"pending.json").exists() for k in ("mapping","dynamic","uniform","generic")),
                    "先恢复前一轮事务")
        elif generic:
            target, folder, baseline, builder = pair["ui"], BASE/"generic", OUTPUT["ui"], generic_mapping
            other, other_hash = SHARED, DYNAMIC_HASH
            require(not any((BASE/k/"pending.json").exists() for k in ("mapping","dynamic","uniform")),
                    "先恢复前一轮事务")
        elif uniform:
            from .font_uniform import build, generate
            target, folder, baseline, builder = resources, BASE/"uniform", RESOURCE_HASH, build
            other, other_hash = pair["ui"], OUTPUT["ui"]
            require(not any((BASE/k/"pending.json").exists() for k in ("mapping","dynamic")),
                    "先恢复前一轮事务")
        elif dynamic:
            if verified:
                candidate = BASE/"dynamic/candidate"
                require(candidate.is_file() and fingerprint(candidate) == DYNAMIC_HASH,
                        "本机缺少匹配的冬青黑体候选")
                build = None
            else:
                from .font_dynamic import build, generate
            target, folder, baseline, builder = SHARED, BASE/"dynamic", SHASH, build
            other, other_hash = pair["ui"], OUTPUT["ui"]
            require(not (BASE/"mapping/pending.json").exists(), "先恢复映射事务")
        else:
            target, folder, baseline, builder = pair["ui"], BASE/"mapping", OUTPUT["ui"], mapping
            other, other_hash = SHARED, SHASH
            require(not (BASE/"dynamic/pending.json").exists(), "先恢复内部字体事务")

        def guard():
            require_stopped()
            if not w6:
                require(not (BASE/"weight-w6/pending.json").exists(), "先恢复 W6 事务")
            if not generic:
                require(not (BASE/"generic/pending.json").exists(), "先恢复通用映射事务")
            if generic or w6:
                expected = "f0a54bfeb384a9e7f60a7fb886c87b49772cf0dff2639b83f36b9fff770aae6b"
                require(fingerprint(resources) == expected and
                        fingerprint(BASE/"uniform"/"original") == RESOURCE_HASH, "内部字表或备份变化")
            if uniform or generic or w6:
                require((w6 or fingerprint(SHARED) == DYNAMIC_HASH) and
                        fingerprint(BASE/"dynamic"/"candidate") == DYNAMIC_HASH and
                        fingerprint(BASE/"dynamic"/"original") == SHASH, "冬青黑体回退或备份异常")
            else:
                require(fingerprint(resources) == RESOURCE_HASH and
                        not (BASE/"uniform/pending.json").exists(), "先撤回统一字形实验")
            require(steam_status(GAME) == steam and snapshot(GAME) == initial and
                    resource_files(GAME) == files and fingerprint(pair["card"]) == OUTPUT["card"]
                    and fingerprint(other) == other_hash, "资源或其他实验已变化")
            lock()
            require_stopped()
        time.sleep(5)
        guard()
        if action != "install":
            require(folder.exists(), "尚无备份")
        old, new, meta = prepare(folder, target, baseline, builder)
        if verified:
            require(meta["candidate"] == DYNAMIC_HASH, "字体候选摘要不匹配")
        elif not (dynamic or uniform or w6):
            audit_sql(old, new, suffix)
        elif action == "install":
            require(generate(old.read_bytes()) == new.read_bytes(), "字体复算不一致")
        report = dict(action=action, metadata=meta, before=signature(), log=stats() if LOG.exists() else {})
        guard()
        result = switch(folder, target, meta, action, guard)
        report.update(result=result, actual=fingerprint(target), after=signature())
        if not (dynamic or uniform or w6) and report["actual"] == meta["candidate"]:
            audit_sql(old, target, suffix)
        save(folder/f"{time.time_ns()}.json", report)
        if not verified:
            print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["install","restore","recover","stats"])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--w6", action="store_true", help="独立对照冬青黑体正文 W6")
    mode.add_argument("--generic", action="store_true", help="保留内部回退并选择无汉字的通用主字体")
    mode.add_argument("--uniform", action="store_true", help="仅在已安装动态回退时统一汉字")
    mode.add_argument("--dynamic", action="store_true", help="仅用于恢复原映射后的下一轮独立试验")
    args = p.parse_args()
    if args.action == "stats":
        print(json.dumps(stats(), ensure_ascii=False))
    else:
        run(args.action, args.dynamic, args.uniform, args.generic, args.w6)
