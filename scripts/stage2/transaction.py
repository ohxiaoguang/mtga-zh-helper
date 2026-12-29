"""两个独立 rename 之间以持久日志保护。所有操作只能作用于模拟库。"""
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat
import traceback
from uuid import uuid4

from .inputs import LAYERS, require
from . import volume
from .inventory import check_space, inventory, live_pair, original_pair, paths, stable
from .merge import check, readonly
from .candidate import candidates, verify_candidate
from .storage import (checksum, copy_checked, directory, exclusive, fingerprint, load,
                      regular, save, sync_dir)


def now():
    return datetime.now(timezone.utc).isoformat()


class Transaction:
    def __init__(self, lab, hook=lambda event: None):
        self.lab = Path(lab)
        self.history = volume.HISTORY / self.lab.name if volume.rehearsal(self.lab) else self.lab
        self.state = self.history / "state.json"
        self.hook = hook
        self._active = None

    def install(self, run):
        return self._operate("install", Path(run))

    def restore(self):
        return self._operate("restore")

    def rollback(self):
        return self._operate("rollback")

    def recover(self):
        return self._operate("recover")

    def _read(self):
        if not os.path.lexists(self.state):
            return None
        record = load(self.state)
        require(record["schema"] == 1, "无法识别的事务记录")
        return record

    def _operate(self, action, run=None):
        with exclusive(self.lab):
            try:
                record = self._read()
                if action == "recover":
                    return self._recover(record)
                require(not record or not record["pending"], "存在未完成事务，请先执行 recover")
                return self._start(action, run, record)
            except Exception as error:
                # 若准备日志未发布，或提交点已越过，就没有可回退的未提交写入。
                failures = [error]
                if action != "recover" and self._active:
                    try:
                        record = self._read()
                        if record and record["pending"] and record["pending"]["id"] == self._active:
                            self._recover(record)
                    except Exception as recovery_error:
                        failures.append(recovery_error)
                try:
                    save(self.history / f"error-{uuid4().hex}.json", {
                        "time": now(), "action": action, "transaction": self._active,
                        "errors": ["".join(traceback.format_exception(e)) for e in failures]})
                except Exception as log_error:
                    failures.append(log_error)
                if len(failures) > 1:
                    raise ExceptionGroup("操作、恢复或记录错误，保留全部现场", failures) from error
                raise
            finally:
                self._active = None

    def _baseline(self, version, create=False):
        if volume.rehearsal(self.lab):
            # 同卷演练只能复用已从实机只读获取的基线，不能用模拟库生成真实备份。
            return volume.backup_files(volume.original_version(version))
        root = self.lab / "originals"
        key = checksum(version)
        target = root / key
        hashes = original_pair(version)
        if create and not os.path.lexists(target):
            # 即使版本号和清单换过，也不能把以前输出的译库认作新的原版。
            for plan in self.lab.glob("tx-*/plan.json"):
                previous = load(plan)
                for k in LAYERS:
                    require(hashes[k] not in {previous["after"][k], previous["before"][k]}
                            or hashes[k] == previous["original"][k],
                            f"拒绝将已知汉化文件登记为纯净备份：{k}")
            root.mkdir(mode=0o700, exist_ok=True)
            directory(root)
            tmp = root / (".new-" + uuid4().hex)
            tmp.mkdir(mode=0o700)
            for layer, src in paths(version).items():
                copy_checked(src, tmp / layer, hashes[layer])
                require(regular(tmp / layer).st_size == version["files"][layer]["bytes"],
                        "原版文件大小不符")
                with readonly(tmp / layer) as db:
                    check(db, layer)
            save(tmp / "metadata.json", {"created": now(), "version": version})
            require(live_pair(self.lab, version) == hashes, "备份期间资源发生变化")
            require(not os.path.lexists(target), "纯净备份已存在")
            tmp.rename(target)
            sync_dir(root)
            sync_dir(self.lab)
        require(os.path.lexists(target), "缺少纯净备份，不允许从已汉化文件重建")
        meta = load(directory(target) / "metadata.json")
        require(meta["version"] == version, "备份版本或文件身份不一致")
        sources = {k: target / k for k in LAYERS}
        for k, path in sources.items():
            require(fingerprint(path) == hashes[k], f"纯净备份损坏：{k}")
        return sources

    def _transaction_dir(self, tx):
        require(re.fullmatch("[0-9a-f]{32}", tx["id"]), "事务编号无效")
        folder = directory(self.history / ("tx-" + tx["id"]))
        require(load(folder / "plan.json") == tx, "事务计划和状态记录不一致")
        return folder

    def _start(self, action, run, record):
        version = inventory(self.lab)
        stable(self.lab, version)
        current = live_pair(self.lab, version)
        original = original_pair(version)
        if not record or record["version"] != version:
            require(action == "install" and current == original,
                    "版本不同或当前文件并非清单原版，拒绝接管")
            record = {"schema": 1, "version": version, "current": current,
                      "pending": None, "last": None}
        require(current == record["current"], "当前文件存在未知变化，拒绝覆盖")
        clean = current == original
        info = None
        if action == "install":
            sources, info = candidates(run, version)
            after = {k: info[k]["output_sha256"] for k in LAYERS}
            check_space(self.lab, version, sources,
                        not volume.rehearsal(self.lab) and not os.path.lexists(self.lab / "originals" / checksum(version)))
            baseline = self._baseline(version, create=clean)
        else:
            baseline = self._baseline(version)
            if action == "restore":
                sources, after = baseline, original
            else:
                last = record["last"]
                require(last and last["action"] != "rollback" and last["after"] == current
                        and last["version"] == version, "无可撤销的上次操作")
                prior = self._transaction_dir(last)
                sources = {k: prior / ("before-" + k) for k in LAYERS}
                after = last["before"]
            check_space(self.lab, version, sources, False)
        if current == after:
            return "unchanged"

        self._active = uuid4().hex
        tx = {"id": self._active, "created": now(), "version": version, "action": action,
              "before": current, "after": after, "original": original,
              "archive": info["archive_sha256"] if info else None,
              "modes": {k: stat.S_IMODE(regular(p).st_mode) & 0o777 for k, p in paths(version).items()}}
        folder = self.history / ("tx-" + tx["id"])
        staging = self.lab / folder.name
        folder.mkdir(mode=0o700)
        if staging != folder:
            staging.mkdir(mode=0o700)
            volume.same_volume(self.lab, folder, staging)
        for k, dest in paths(version).items():
            copy_checked(dest, folder / ("before-" + k), current[k])
            staged = staging / ("after-" + k)
            copy_checked(sources[k], staged, after[k], tx["modes"][k])
            if action == "install":
                verify_candidate(run, k, baseline[k], staged)
            else:
                with readonly(staged) as db:
                    check(db, k)
        sync_dir(staging)
        save(folder / "plan.json", tx)
        sync_dir(self.history)
        sync_dir(self.lab)
        require(live_pair(self.lab, version) == current, "准备事务期间原文件变化")
        record.update(pending=tx, phase="prepared", completed=[])
        save(self.state, record)
        self.hook("prepared")
        self._switch(record, folder, current.copy(), undo=False)
        self.hook("before-commit")
        require(live_pair(self.lab, version) == after, "提交前文件校验失败")
        # 唯一提交点。current 和 pending 不分两次写，避免提交成功却被下次回滚。
        record.update(current=after, pending=None, last=tx, phase="committed")
        save(self.state, record)
        self.hook("committed")
        return "committed"

    def _switch(self, record, folder, expected, undo):
        tx = record["pending"]
        version = tx["version"]
        goal = tx["before" if undo else "after"]
        phase = "reverting" if undo else "installing"
        staging = directory(self.lab / folder.name)
        volume.same_volume(self.lab, folder, staging)
        order = list(reversed(LAYERS)) if undo else list(LAYERS)
        for k in order:
            if goal[k] == expected[k]:
                continue
            staged = staging / ("after-" + k)
            if undo:
                # 回退时不消耗唯一的 before 副本，二次中断可以重试。
                staged = staging / ("retry-" + uuid4().hex)
                copy_checked(folder / ("before-" + k), staged, goal[k], tx["modes"][k])
            self.hook(f"{phase}:before:{k}")
            require(fingerprint(staged) == goal[k], "暂存文件变化")
            require(live_pair(self.lab, version) == expected, "发现未知文件变化，停止替换")
            dest = paths(version)[k]
            volume.replace_replica(self.lab, staged, dest)
            self.hook(f"{phase}:renamed:{k}")
            sync_dir(dest.parent)
            sync_dir(staging)
            expected[k] = goal[k]
            require(fingerprint(dest) == goal[k], "替换后校验失败")
            record.update(phase=phase, completed=record["completed"] + [k])
            save(self.state, record)
            self.hook(f"{phase}:recorded:{k}")

    def _recover(self, record):
        if not record or not record["pending"]:
            return "idle"
        tx = record["pending"]
        version = inventory(self.lab)
        require(record["version"] == tx["version"] == version and tx["before"] == record["current"]
                and original_pair(version) == tx["original"], "中断事务与当前资源身份不一致")
        folder = self._transaction_dir(tx)
        # 不能依赖 completed：崩溃可能发生在 rename 已成功但日志尚未更新时。
        actual = live_pair(self.lab, version)
        for k in LAYERS:
            require(actual[k] in (tx["before"][k], tx["after"][k]), f"未知状态：{k}，保留现场")
            require(fingerprint(folder / ("before-" + k)) == tx["before"][k], f"回退副本损坏：{k}")
        record.update(phase="reverting", completed=[])
        save(self.state, record)
        self._switch(record, folder, actual, undo=True)
        require(live_pair(self.lab, version) == tx["before"], "恢复后指纹校验失败")
        # 上一次恢复可能已经完成最后一次 rename，却没来得及同步目录。
        sync_dir(paths(version)["card"].parent)
        record.update(pending=None, phase="reverted", reverted=tx["id"])
        save(self.state, record)
        return "reverted"
