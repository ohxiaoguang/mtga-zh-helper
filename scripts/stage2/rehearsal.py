"""在 MacData 新建隔离副本，演练同卷安装与中断恢复。没有正式安装入口。"""
import argparse
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import volume
from .candidate import candidates
from .inputs import LAYERS, ROOT, require
from .inventory import inventory, original_pair, paths
from .merge import check, readonly
from .simulation import populate, status
from .storage import checksum, directory, fingerprint, load, regular, save
from .transaction import Transaction, now

# 子进程只允许操作临时演练库，不接受正式目标路径。硬退出跳过 finally 和自动回滚。
INTERRUPT = """
import os, sys
from scripts.stage2.volume import STAGING, validate_lab
from scripts.stage2.transaction import Transaction
lab = STAGING / sys.argv[1]
validate_lab(lab)
def interrupt(event):
    if event == sys.argv[3]:
        os._exit(91)
op = Transaction(lab, interrupt)
{"restore": op.restore, "recover": op.recover}[sys.argv[2]]()
"""


def crash(lab, action, event):
    result = subprocess.run([sys.executable, "-c", INTERRUPT,
                             lab.name, action, event], timeout=180)
    require(result.returncode == 91, f"未触发预期中断：{action} {event}，退出码 {result.returncode}")


def baseline_stamp(folder):
    return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, fingerprint(p))
            for p in folder.iterdir()}


def rehearse(backup_id, run):
    require(re.fullmatch("[a-f0-9]{64}", backup_id), "无效备份编号")
    require(run.parent == ROOT and run.name.startswith("run-"), "无效候选目录")
    volume.workspace()
    base = directory(volume.BACKUPS / backup_id)
    metadata = load(base / "metadata.json")
    version = metadata["version"]
    require(version == volume.original_version(version) and checksum(version) == backup_id,
            "备份版本身份不匹配")
    backup = volume.backup_files(version)
    initial = baseline_stamp(base)
    _, summary = candidates(directory(run), version)
    translated = {k: summary[k]["output_sha256"] for k in LAYERS}
    clean = original_pair(version)
    require(all(clean[k] != translated[k] for k in LAYERS), "测试需要两份都有实际差异的候选")
    lab = volume.new_rehearsal()
    print("演练编号", lab.name, flush=True)
    inputs = {k: (p, clean[k]) for k, p in backup.items()}
    modes = {p.name: metadata["modes"][k] for k, p in backup.items()}
    populate(lab, version, inputs, modes)
    op = Transaction(lab)
    shadow = inventory(lab)
    require(volume.original_version(shadow) == version, "演练库身份不匹配")
    report = {"kind": "rehearsal", "started": now(), "backup": backup_id, "run": run.name,
              "lab": lab.name, "original": clean, "translated": translated, "events": []}

    def verify(step, expected, pending=False):
        actual = status(lab)
        require(actual["current"] == expected and bool(actual["pending"]) == pending,
                f"恢复状态或摘要异常：{step}")
        report["events"].append({"step": step, "time": now(), **actual})
        save(op.history / "result.json", report)
        print(step, actual["phase"], flush=True)

    verify("初始副本", clean)
    op.install(run)
    verify("两库替换完成", translated)
    crash(lab, "restore", "installing:renamed:card")
    verify("第一库更名后、进度落盘前中断", {**translated, "card": clean["card"]}, True)
    require(op.recover() == "reverted" and op.recover() == "idle", "恢复不幂等")
    verify("重新进入并重复恢复", translated)
    crash(lab, "restore", "before-commit")
    verify("两库已换、提交前中断", clean, True)
    crash(lab, "recover", "reverting:renamed:ui")
    verify("逆序回退期间二次中断", {**clean, "ui": translated["ui"]}, True)
    op.recover()
    verify("二次恢复完成", translated)

    def fail_second(event):
        if event == "installing:before:ui":
            raise OSError(errno.ENOSPC, "模拟第二库写入前空间不足")

    try:
        Transaction(lab, fail_second).restore()
    except OSError as exc:
        if exc.errno != errno.ENOSPC or not str(exc).endswith("模拟第二库写入前空间不足"):
            raise
    else:
        raise RuntimeError("未触发空间不足故障")
    verify("模拟空间不足后自动回退", translated)
    op.restore()
    verify("从纯净备份恢复原版", clean)
    for key, dst in paths(shadow).items():
        require(not dst.samefile(backup[key]), "模拟库与备份不能是同一文件")
        require(regular(dst).st_mode & 0o777 == modes[dst.name], "原始权限位不一致")
        with readonly(dst) as db:
            check(db, key)
    for plan in op.history.glob("tx-*/plan.json"):
        tx = load(plan)
        for k in LAYERS:
            require(fingerprint(plan.parent / ("before-" + k)) == tx["before"][k], "事务快照损坏")
    require(initial == baseline_stamp(base), "首次备份发生变化")
    report.update(passed=True, finished=now(), backup_unchanged=True)
    save(op.history / "result.json", report)
    return op.history / "result.json"


def existing_lab(name):
    lab = volume.STAGING / name
    require(lab.name == name and volume.rehearsal(lab), "只接受 MacData 演练编号")
    volume.validate_lab(lab)
    return lab


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run")
    run.add_argument("backup_id")
    run.add_argument("candidate")
    for name in ("status", "recover"):
        commands.add_parser(name).add_argument("simulation")
    args = parser.parse_args()
    if args.action == "run":
        require(Path(args.candidate).name == args.candidate, "只接受候选编号")
        print(rehearse(args.backup_id, ROOT / args.candidate))
    else:
        lab = existing_lab(args.simulation)
        if args.action == "recover":
            print(Transaction(lab).recover())
        print(json.dumps(status(lab), indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    main()
