"""对真实安装做一次只读观察。唯一写入是助手私有的维护锁与报告。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from .candidate import candidates, verify_candidate
from . import volume
from .inputs import ROOT, require
from .inventory import paths, resource_files
from .merge import check, readonly
from .safety import maintenance_lock, require_stopped, snapshot, steam_status
from .storage import directory, fingerprint, regular

QUIET_SECONDS = 5
STEPS = ("共享维护锁", "MTGA 进程", "Steam 更新状态", "资源稳定窗口", "原版数据库",
         "候选兼容性", "磁盘空间", "结束复核")


def observe(game, run, report, lock_folder):
    report["step"] = STEPS[0]
    with maintenance_lock(lock_folder) as check_lock:
        return observe_locked(game, run, report, check_lock)


def observe_locked(game, run, report, check_lock):
    """由上层持有同一维护锁直到预检和可选的备份发布全部结束。"""
    steps = report["checks"]
    steps[STEPS[0]] = "与启动器共用 launcher.lock，已独占取得"
    report["step"] = STEPS[1]
    require_stopped()
    report["process_samples"] = 1
    steps[STEPS[1]] = "未发现应用标识 com.wizards.mtga 或进程名 MTGA"
    report["step"] = STEPS[2]
    steam = steam_status(game)
    report["steam"] = steam
    steps[STEPS[2]] = (f"客户端 {steam['version']}，当前及目标 build {steam['build']}，"
                       f"StateFlags={steam['flags']}。下载与暂存计数均完成，无待更新迹象")

    def checkpoint():
        check_lock()
        require_stopped()
        report["process_samples"] += 1
        require(steam_status(game) == steam, "观察期间 Steam 状态变化")

    report["step"] = STEPS[3]
    parent = volume.transaction_parent(game)
    initial = snapshot(game)
    files = resource_files(game)
    version = {**steam, "files": files}
    start = time.monotonic()
    for _ in range(2):
        time.sleep(QUIET_SECONDS / 2)
        checkpoint()
        require(snapshot(game) == initial, "观察期间游戏文件或资源目录发生变化")
    observed = time.monotonic() - start
    require(observed >= QUIET_SECONDS and
            time.time_ns() - max(s[3] for s in initial.values()) >= QUIET_SECONDS * 10**9,
            "资源过新或时间戳异常")
    report["quiet_seconds"] = round(observed, 2)
    report["entries"] = len(initial)
    steps[STEPS[3]] = (f"{len(initial):,} 个文件和目录，三次快照一致，间隔共 {observed:.2f} 秒。"
                       "无下载临时文件或 SQLite 旁文件")

    report["step"] = STEPS[4]
    targets = paths(version)
    report["databases"] = {}
    for layer, path in targets.items():
        checkpoint()
        require(regular(path).st_size == files[layer]["bytes"]
                and fingerprint(path) == files[layer]["sha256"], f"{layer} 与本地资源清单不符")
        with readonly(path) as db:
            tables = check(db, layer)
        report["databases"][layer] = {"file": path.name, "sha256": files[layer]["sha256"],
                                     "bytes": files[layer]["bytes"], "tables": len(tables),
                                     "integrity_check": "ok"}
    steps[STEPS[4]] = "两库清单记录唯一，长度、SHA-256、表结构和 SQLite 完整性通过"

    report["step"] = STEPS[5]
    sources = {}
    if run is not None:
        require(run.parent == ROOT and run.name.startswith("run-"), "候选目录无效")
        sources, summary = candidates(directory(run), version)
        rows_hash = fingerprint(run / "rows.jsonl")
        for key, src in sources.items():
            checkpoint()
            n = verify_candidate(run, key, targets[key], src)
            report["databases"][key].update(changes=n, candidate_sha256=summary[key]["output_sha256"])
        report["candidate"] = run.name
        steps[STEPS[5]] = "候选版本、输入输出哈希及逐表逐行差异符合阶段 2A 计划"
    else:
        report["skipped"] = [STEPS[5]]
    report["step"] = STEPS[6]
    sizes = [f["bytes"] for f in files.values()]
    staged = sum(regular(p).st_size for p in sources.values()) if run else sum(sizes)
    # 仅为当前事务保留操作前副本、候选、最大单文件回退和余量。
    need = sum(sizes) + staged + max(sizes) + 16*1024**2
    free = shutil.disk_usage(parent).free
    report["space"] = {"estimate": need, "game_free": free,
                       "same_volume": True, "temporary_parent": str(parent)}
    require(free >= need, "游戏卷可用空间不足")
    steps[STEPS[6]] = (f"游戏卷可用 {free/1024**3:.2f} GiB，暂存和回退共需约 "
                       f"{need/1024**3:.2f} GiB")

    report["step"] = STEPS[7]
    checkpoint()
    if run:
        require(candidates(run, version) == (sources, summary) and
                rows_hash == fingerprint(run / "rows.jsonl"), "候选或差异计划在检查期间变化")
    for k, path in targets.items():
        require(fingerprint(path) == files[k]["sha256"], "复核发现原始内容变化")
    require(snapshot(game) == initial and resource_files(game) == files, "结束时资源有变化")
    volume.transaction_parent(game)
    checkpoint()
    steps[STEPS[7]] = (f"进程检查 {report['process_samples']} 次，结束时清单、文件元数据、"
                       "两库摘要和锁身份均未变化")
    return initial


def inspect(game, run=None, lock_folder=ROOT.parent):
    report = {"started": datetime.now().astimezone().isoformat(timespec="seconds"),
              "checks": {}, "passed": False, "read_only": True}
    try:
        observe(game, run, report, lock_folder)
        report["passed"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    report["finished"] = datetime.now().astimezone().isoformat(timespec="seconds")
    return report


def render(report):
    result = "通过" if report["passed"] else "未通过"
    lines = ["# mtga-zh-helper · 实机只读预检", "",
             f"**{result}**　{report['started']} 至 {report['finished']}", "",
             "结果仅适用于本次观察。未测试写入权限，未安装或恢复任何游戏文件。"
             "预检结束后释放维护锁，未来执行安装时必须重新检查。", ""]
    for name in STEPS:
        if not report["passed"] and name == report["step"]:
            lines.append(f"- **{name}未通过**　{report['error']}")
        elif name in report["checks"]:
            lines.append(f"- **{name}**　{report['checks'][name]}")
        else:
            lines.append(f"- **{name}**　未执行")
    if "steam" in report:
        steam = report["steam"]
        lines.extend(["", f"Steam 已下载和应下载均为 {steam['downloaded']:,} 字节，"
                       f"已暂存和应暂存均为 {steam['staged']:,} 字节。"
                       "UpdateResult、StagingSize 和 ScheduledAutoUpdate 均为 0。"
                       "只检查本地记录，未联网查询新版本。"])
    if "space" in report:
        lines.extend(["", f"临时文件预定位置 `{report['space']['temporary_parent']}` 与游戏资源同卷。"
                      "未创建目录、临时文件或长期备份。"])
    if report.get("candidate"):
        lines.extend(["", f"本次候选为 `{report['candidate']}`。"])
    for key, db in report.get("databases", {}).items():
        label = "卡牌" if key == "card" else "界面"
        lines += ["", f"## {label}数据库", "", f"- 原文件 `{db['file']}`",
                  f"- {db['bytes']:,} 字节，{db['tables']} 张表，integrity_check 为 ok",
                  f"- 原文件 SHA-256 `{db['sha256']}`"]
        if "changes" in db:
            lines += [f"- 候选 SHA-256 `{db['candidate_sha256']}`",
                      f"- 计划变更 {db['changes']:,} 行，未写入原件"]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--candidate", help="可选，指定已验证的阶段 2A run- 目录名")
    args = parser.parse_args()
    os.umask(0o077)
    game = args.game.absolute()
    require(ROOT.resolve() == ROOT and not ROOT.resolve().is_relative_to(game.resolve()),
            "报告目录必须独立于游戏目录")
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    run = ROOT / args.candidate if args.candidate else None
    report = inspect(game, run)
    folder = Path(tempfile.mkdtemp(dir=ROOT, prefix="preflight-"))
    (folder / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    (folder / "report.md").write_text(render(report), encoding="utf-8")
    print(folder / "report.md")
    if not report["passed"]:
        print(report["error"])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
