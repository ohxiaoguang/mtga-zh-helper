"""本机阶段 2 首次安装。只接受已审核候选，恢复只处理本次中断。"""
import argparse
from datetime import datetime
import os
import re
import stat
import time
from uuid import uuid4

from . import volume
from .inputs import ROOT, require
from .inventory import original_pair, paths, resource_files
from .merge import check, readonly
from .preflight import observe_locked, QUIET_SECONDS
from .safety import maintenance_lock, require_stopped, snapshot, steam_status
from .storage import copy_checked, directory, fingerprint, load, regular, save, sync_dir

RUN = ROOT / "run-8pujvu_r"
OUTPUT = {
    "card": "86bdf87a39d141a31850b16682cc7bbdad09747ddfe0a3520b4cfbeb0fbfe2c1",
    "ui": "d47ea32fcc6cd4b4ce15771ad12a775ee991de7a94d4cda8854e599c33c69ab1",
}


class Installation:
    def __init__(self, lock, initial, steam, files):
        self.game = volume.GAME
        self.parent = self.game.parent
        self.lock, self.steam, self.files = lock, steam, files
        self.targets = paths({"files": files})
        self.raw = self.targets["card"].parent
        self.before = original_pair({"files": files})
        self.output = OUTPUT
        self.sources = {k: RUN / p.name for k,p in self.targets.items()}
        self.pending = self.parent / ".mtga-cn-pending.json"
        self.done = self.parent / ".mtga-cn-committed.json"
        self.baseline = self.filtered(initial)

    def filtered(self, entries):
        ignored = {str(p) for p in self.targets.values()} | {str(self.raw)}
        return {k: v for k, v in entries.items() if k not in ignored}

    def guard(self):
        self.lock()
        require_stopped()
        require(steam_status(self.game) == self.steam and resource_files(self.game) == self.files,
                "Steam 或资源版本变化")
        require(self.filtered(snapshot(self.game)) == self.baseline, "非目标资源变化")
        volume.same_volume(self.parent, self.raw, self.game)
        if "font" in self.targets:
            from ..font_uniform import RESOURCE_HASH
            require(fingerprint(self.targets["font"].parent/"resources.assets") == RESOURCE_HASH,
                    "内部资源版本已变化，保留现场")
        require_stopped()

    def current(self):
        pair = {k: fingerprint(p) for k, p in self.targets.items()}
        require(all(h in (self.before[k], self.output[k]) for k, h in pair.items()), "未知库，保留现场")
        return pair

    def temp(self, k, kind):
        return self.parent / f".mtga-cn-{self.token}-{kind}-{k}"

    def swap(self, k, kind, expected):
        src, dst = self.temp(k, kind), self.targets[k]
        wanted = (self.output if kind == "after" else self.before)[k]
        require(fingerprint(src) == wanted and self.current() == expected, "替换前摘要异常")
        self.guard()
        info = regular(src)
        require(info.st_dev == regular(dst).st_dev and fingerprint(dst) == expected[k], "目标变化")
        self.lock()
        require_stopped()
        os.replace(src, dst)
        sync_dir(dst.parent)
        sync_dir(self.parent)
        require(os.path.samestat(info, regular(dst)) and fingerprint(dst) == wanted, "替换复核失败")

    def validate(self, expected):
        for k, path in self.targets.items():
            if k == "font":
                continue  # 字体由生成器逐对象复读，此处按已验证的完整摘要核对
            with readonly(path) as db:
                check(db, k)
        require(self.current() == expected, "目标文件最终摘要异常")
        self.guard()

    def recover(self):
        committed = os.path.lexists(self.done)
        require(committed != os.path.lexists(self.pending), "无唯一的事务记录")
        journal = self.done if committed else self.pending
        record = load(journal)
        require(record["steam"] == self.steam and record["files"] == self.files
                and record.get("before", original_pair({"files": self.files})) == self.before
                and record["output"] == self.output and re.fullmatch("[a-f0-9]{32}", record["id"]),
                "事务身份不符")
        self.token = record["id"]
        self.guard()
        pair = self.current()
        if not committed:
            for k in reversed(self.targets):
                if pair[k] != self.before[k]:
                    self.swap(k, "before", pair)
                    pair[k] = self.before[k]
        self.validate(self.output if committed else self.before)
        # 仅清理本次事务已知文件，记录最后移除，清理中断可重试。
        for k in self.targets:
            for kind in ("before", "after"):
                path = self.temp(k, kind)
                if os.path.lexists(path):
                    regular(path)
                    path.unlink()
        sync_dir(self.parent)
        require(load(journal) == record, "事务记录变化")
        journal.unlink()
        sync_dir(self.parent)
        return "installed" if committed else "rolled-back"

    def apply(self):
        self.token = uuid4().hex
        self.guard()
        require(self.current() == self.before, "操作前两库与登记版本不符")
        volume.transaction_parent(self.game)
        save(self.pending, dict(id=self.token, steam=self.steam, files=self.files, before=self.before, output=self.output))
        try:
            for k, dst in self.targets.items():
                if self.before[k] == self.output[k]:
                    continue
                mode = stat.S_IMODE(regular(dst).st_mode) & 0o777
                copy_checked(dst, self.temp(k, "before"), self.before[k], mode)
                copy_checked(self.sources[k], self.temp(k, "after"), self.output[k], mode)
            sync_dir(self.parent)
            pair = self.before.copy()
            for k in self.targets:
                if pair[k] == self.output[k]:
                    continue
                self.swap(k, "after", pair)
                pair[k] = self.output[k]
            self.validate(self.output)
            os.rename(self.pending, self.done)
            sync_dir(self.parent)
        except Exception:
            self.recover()
            raise
        return self.recover()


def execute(action, report):
    game = volume.GAME
    with maintenance_lock() as lock:
        if action == "install":
            initial = observe_locked(game, directory(RUN), report, lock)
            steam = report["steam"]
            files = resource_files(game)
            for k, row in report["databases"].items():
                require(row["sha256"] == files[k]["sha256"] and row["candidate_sha256"] == OUTPUT[k],
                        "预检与已审核候选不一致")
            op = Installation(lock, initial, steam, files)
            report["step"] = "安装与复验"
            result = op.apply()
        else:
            require_stopped()
            steam = steam_status(game)
            initial = snapshot(game)
            time.sleep(QUIET_SECONDS)
            require(initial == snapshot(game), "恢复前资源未稳定")
            op = Installation(lock, initial, steam, resource_files(game))
            result = op.recover()
        report["result"] = result
        report["actual"] = op.current()
        require(report["actual"] == (OUTPUT if result == "installed" else op.before), "结束复核异常")
        volume.transaction_parent(game)
        op.guard()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "recover"])
    args = parser.parse_args()
    os.umask(0o077)
    report = {"checks": {}, "action": args.action, "started": datetime.now().astimezone().isoformat()}
    log = ROOT / f"installation-{uuid4().hex}.json"
    try:
        execute(args.action, report)
        print(report["result"], report["actual"])
    except BaseException as error:
        import traceback
        report["error"] = traceback.format_exc()
        raise
    finally:
        report["finished"] = datetime.now().astimezone().isoformat()
        save(log, report)
        print(log)
