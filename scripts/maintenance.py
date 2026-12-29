"""更新、安装、还原及启动门禁。只接受本机已登记的 Steam 安装和已验证的原版。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from .stage2.inputs import ROOT, SOURCE, extract, metadata, require
from .stage2.install import Installation, OUTPUT, RUN
from .stage2.inventory import paths, resource_files, original_pair
from .stage2.merge import merge
from .stage2.safety import maintenance_lock, snapshot, steam_status, require_stopped
from .stage2.storage import load, save, fingerprint, checksum, directory, copy_checked
from .stage2.volume import GAME, transaction_parent

LOCAL = ROOT.parent
STATE = LOCAL/"updates"
PLAN = STATE/"transaction.json"
LATEST = STATE/"latest.json"
FIRST = {
    "version": "2026.66.20",
    "build": "27298173",
    "archive_sha256": "38a0522cd5e57d8341403fdb16f8d73d97f60e148efbbea6eda2c10a8f6ad936",
    "card": {
        "input_sha256": "0dada8b6a44c471de6dbee0ae89f627b51cddc031ab4235da6d1e1197d7befd2"
    },
    "ui": {
        "input_sha256": "6dd8fff42c8f2060a5f88f0f1ec3238514694088794cf09e7016e38a56d33d2b"
    }
}
KEYS = ("card","ui")


def pair_hash(pair):
    return {k:fingerprint(p) for k,p in pair.items()}


def identity(steam, files):
    return dict(build=steam["build"],version=steam["version"],files=files)


def known(version, pair):
    if pair == original_pair(version):
        return ""
    if pair == OUTPUT and all(version[k] == FIRST[k] for k in ("version","build")) and all(
            version["files"][k]["sha256"] == FIRST[k]["input_sha256"] for k in KEYS):
        return FIRST["archive_sha256"]
    index = STATE/(checksum([version,pair])+".json")
    if index.exists():
        record = load(index)
        require(record["version"] == version and record["pair"] == pair, "更新记录不匹配")
        return record["sha"]
    return None


def partial(version, pair):
    original = original_pair(version)
    return (pair != original and pair != OUTPUT
            and all(version[k] == FIRST[k] for k in ("version", "build"))
            and all(original[k] == FIRST[k]["input_sha256"] for k in KEYS)
            and all(pair[k] in (original[k], OUTPUT[k]) for k in KEYS))


def baseline(version):
    # 仅复用经过当前清单双重验证的原版，不能按文件名推断。
    expected = original_pair(version)
    for folder in (ROOT/"simulations").glob("sim-*/originals/*"):
        src = {k:folder/k for k in KEYS}
        if all(p.is_file() for p in src.values()) and pair_hash(src) == expected:
            return src
    raise ValueError("没有与当前清单匹配的原版，已停止，请先取得同版本原版资源")


def download(url, path, limit, seconds):
    subprocess.run(["/usr/bin/curl","-q","-fsS","--proto","=https","--connect-timeout","3",
                    "--max-time",str(seconds),"--max-filesize",str(limit),"-o",str(path),url],
                   timeout=seconds+2,check=True,stderr=subprocess.DEVNULL)


def remote():
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        f = Path(tmp)/"version.json"
        download(SOURCE,f,65536,4)
        sha,url = metadata(f)
        save(LATEST,dict(sha=sha,time=time.time()))
        return sha,url


def pending():
    return [p for p in GAME.parent.iterdir() if p.name.lower().startswith(".mtga-cn-")]


def font_pending():
    return any((LOCAL/"font-experiments").glob("*/*/*/pending.json"))


def status():
    steam = steam_status(GAME)
    version = identity(steam,resource_files(GAME))
    pair = paths(version)
    actual = pair_hash(pair)
    current = known(version,actual)
    mixed = current is None and partial(version, actual)
    latest = load(LATEST)["sha"] if LATEST.is_file() else ""
    from .font_experiment import SHARED, SHASH, BASE
    from .font_uniform import DYNAMIC_HASH
    mode = "轻量数据库" if current else "原版数据库" if current == "" else "数据库未识别"
    if mixed:
        mode = "卡牌原版 · 界面汉化" if actual["card"] == version["files"]["card"]["sha256"] else "卡牌汉化 · 界面原版"
    font = {DYNAMIC_HASH:"冬青黑体 W3/W6", SHASH:"原版字体"}.get(fingerprint(SHARED),"字体未识别")
    mode += " · " + font
    recovery = None
    if font_pending():
        recovery = "font-recover" if (BASE/"dynamic/pending.json").is_file() else "manual"
    elif pending():
        recovery = "recover"
    return dict(mode=mode, font=font, recovery=recovery, game=str(GAME), version=steam["version"],build=steam["build"],
                state="需要恢复" if recovery else
                    "部分汉化" if mixed else "未知版本" if current is None else "已汉化" if current else "原版",
                installed=current or "",latest=latest,
                date=datetime.fromtimestamp(max(p.stat().st_mtime for p in pair.values())).strftime("%Y-%m-%d %H:%M"))


def check():
    info = status()
    if info["state"] not in ("原版","已汉化"):
        return info
    sha,_ = remote()
    info["latest"] = sha
    info["update"] = bool(info["installed"] and info["installed"] != sha)
    if info["update"]:
        baseline(identity(steam_status(GAME),resource_files(GAME)))
    return info


def candidate(folder, originals, targets, sha, url):
    archive = folder/"package.zip"
    if (ROOT/"package.zip").exists() and fingerprint(ROOT/"package.zip") == sha:
        archive = ROOT/"package.zip"
    else:
        download(url,archive,512*1024**2,180)
    translations = extract(archive,sha,folder)
    out = {}
    with (folder/"rows").open("x") as rows, (folder/"review").open("x") as review:
        for k in KEYS:
            out[k] = folder/targets[k].name
            result = merge(originals[k],translations[k],out[k],k,rows,review)
            require(result["integrity_check"] == "ok" and
                    result["output_sha256"] != result["input_sha256"], "候选缺少有效变更")
    return out


def transaction(action, expected=None, simulate=False):
    with maintenance_lock() as lock:
        require_stopped()
        require(not font_pending(),"存在未处理的字体实验，请先恢复")
        steam = steam_status(GAME)
        initial = snapshot(GAME)
        files = resource_files(GAME)
        version = identity(steam,files)
        tx = Installation(lock,initial,steam,files)
        time.sleep(5)
        require(snapshot(GAME)==initial,"资源仍在变化")
        tx.guard()
        if action=="recover":
            if not pending():
                return "无待恢复事务"
            require(tx.pending.exists() or tx.done.exists(),"发现未知暂存文件，保留现场")
            rec = load(tx.pending if tx.pending.exists() else tx.done)
            if "before" in rec and PLAN.exists():
                plan = load(PLAN)
                require(plan["version"] == version and plan["before"]==rec["before"]
                        and plan["output"]==rec["output"],"事务与本地记录不符")
                tx.before,tx.output = plan["before"],plan["output"]
            result = tx.recover()
            transaction_parent(GAME)
            return "已完成提交" if result=="installed" else "已回退"
        transaction_parent(GAME)
        before = pair_hash(tx.targets)
        current = known(version,before)
        mixed = current is None and partial(version, before)
        require(current is not None or mixed, "当前库状态未知，保留原件")
        if action == "repair":
            require(mixed, "仅修复同版本已验证的部分汉化")
            sources = {k:RUN/p.name for k,p in tx.targets.items()}
            require(pair_hash(sources) == OUTPUT, "本机缺少已验证的同版本汉化副本")
            save(PLAN,dict(version=version,before=before,output=OUTPUT))
            tx.before,tx.output,tx.sources = before,OUTPUT,sources
            tx.apply()
            return "汉化数据库已修复，请检查字体状态"
        require(not mixed or action == "restore", "请先修复部分汉化或恢复原版")
        if action=="restore" and current == "":
            return "已是原版"
        raw = baseline(version) if current or mixed else tx.targets
        size = sum(p.stat().st_size for p in raw.values())
        require(shutil.disk_usage(GAME).free > size*4 and shutil.disk_usage(STATE).free > size*6,
                "剩余空间不足")
        with tempfile.TemporaryDirectory(dir=STATE) as tmp:
            folder = Path(tmp)
            originals = {}
            for k,p in raw.items():
                originals[k] = folder/k
                copy_checked(p,originals[k],files[k]["sha256"])
            sha = ""
            if action=="restore":
                src = originals
            else:
                sha,url = metadata(ROOT/"version.json") if simulate else remote()
                require(not expected or sha==expected,"远端版本变化，请重新检查")
                if current==sha and not simulate:
                    return "已是最新版本"
                src = candidate(folder,originals,tx.targets,sha,url)
            after = pair_hash(src)
            tx.guard()
            if simulate:
                return dict(output=after, matches=after==before)
            if sha:
                save(STATE/(checksum([version,after])+".json"),dict(version=version,pair=after,sha=sha))
            save(PLAN,dict(version=version,before=before,output=after))
            tx.before,tx.output,tx.sources = before,after,src
            tx.apply()
            return "已更新汉化" if sha else "两份数据库已恢复原版"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["status","check","update","repair","restore","recover","simulate","font","font-recover"])
    parser.add_argument("expected",nargs="?")
    args=parser.parse_args()
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    directory(STATE)
    try:
        if args.action in ("font","font-recover"):
            from .font_experiment import run
            run("install" if args.action=="font" else "recover", dynamic=True, verified=True)
            data={"message":"字体操作完成，请刷新后核对当前模式"}
        elif args.action=="status":
            data=status()
        elif args.action=="check":
            data=check()
        else:
            data={"message":transaction(args.action,args.expected,args.action=="simulate")}
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
        data={"error":"网络或进程探针不可用，已停止本次检查"}
    except Exception as exc:
        data={"error":str(exc)[:220]}
    if args.action!="status":
        with (STATE/"events.jsonl").open("a") as log:
            print(json.dumps(dict(time=datetime.now().isoformat(timespec="seconds"),action=args.action,
                                  result=data.get("error","完成")),ensure_ascii=False),file=log)
    print(json.dumps(data,ensure_ascii=False))


if __name__=="__main__":
    main()
