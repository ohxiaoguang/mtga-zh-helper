"""固定 MacData 目录的首次纯净备份。只读打开正式资源，不提供安装入口。"""
import argparse
from datetime import datetime
import os
from pathlib import Path
from uuid import uuid4

from . import volume
from .inputs import ROOT, require
from .inventory import original_pair, paths, resource_files
from .preflight import observe_locked
from .safety import maintenance_lock, require_stopped, snapshot, steam_status
from .storage import checksum, fingerprint, save


def prepare(run):
    game = volume.GAME
    report = {"checks": {}, "started": datetime.now().astimezone().isoformat(timespec="seconds")}
    with maintenance_lock() as check_lock:
        device = volume.workspace()
        initial = observe_locked(game, run, report, check_lock)
        steam = report["steam"]
        version = {"game": str(game), "build": steam["build"], "version": steam["version"],
                   "files": resource_files(game)}
        expected = {key: db["sha256"] for key, db in report["databases"].items()}
        require(original_pair(version) == expected, "预检后资源清单发生变化")

        def recheck():
            require(volume.workspace() == device, "外置卷发生变化")
            require_stopped()
            for key, path in paths(version).items():
                require(fingerprint(path) == expected[key], "正式资源在备份期间变化")
            require(snapshot(game) == initial and resource_files(game) == version["files"]
                    and steam_status(game) == steam, "备份期间资源或 Steam 状态变化")
            check_lock()
            require_stopped()

        sources = volume.capture(version, recheck)
        recheck()
        report.update(backup=checksum(version), kind="backup-only", game_unchanged=True,
                      finished=datetime.now().astimezone().isoformat(timespec="seconds"))
        save(volume.HISTORY / ("prepare-" + uuid4().hex + ".json"), report)
        return sources["card"].parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", help="已验证的阶段 2A 候选目录名")
    args = parser.parse_args()
    os.umask(0o077)
    require(Path(args.candidate).name == args.candidate, "只接受候选编号")
    print(prepare(ROOT / args.candidate))
