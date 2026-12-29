"""阶段 2B 的唯一命令入口。真实安装目录只能作为 create 的只读输入。"""
import argparse
import base64
import json
import os
from pathlib import Path
import plistlib
import stat

from .inputs import ROOT, identity, originals, require
from .inventory import game_path, inventory, live_pair, original_pair
from .storage import LABS, copy_checked, exclusive, load, new_lab
from .transaction import Transaction


def populate(lab, version, inputs, modes=None):
    """只复制两份数据文件。重建最小测试清单，不复制应用、账户或 Steam 配置。"""
    with exclusive(lab):
        game = game_path(lab)
        downloads = game / "MTGA_Data/Downloads"
        raw = downloads / "Raw"
        raw.mkdir(parents=True)
        contents = game / "MTGA.app/Contents"
        contents.mkdir(parents=True)
        with (contents / "Info.plist").open("xb") as stream:
            plistlib.dump({"CFBundleIdentifier": "com.wizards.mtga",
                           "CFBundleShortVersionString": version["version"]}, stream)
        (lab / "steamapps/appmanifest_2141910.acf").write_text(
            '"appid" "2141910"\n"StateFlags" "4"\n"installdir" "MTGA"\n'
            f'"buildid" "{version["build"]}"\n')
        assets = []
        for path, sha, *_ in inputs.values():
            info = path.stat()
            mode = modes[path.name] if modes is not None else stat.S_IMODE(info.st_mode) & 0o777
            copy_checked(path, raw / path.name, sha, mode)
            assets.append({"Name": path.name, "Length": info.st_size,
                           "sha256": base64.b64encode(bytes.fromhex(sha)).decode()})
        (downloads / "Manifest_simulation.mtga").write_text(json.dumps({"Assets": assets}))
        replica = inventory(lab)
        require(live_pair(lab, replica) == original_pair(replica), "模拟库复核失败")


def create(game):
    game = game.resolve(strict=True)
    require(not LABS.resolve().is_relative_to(game), "模拟目录不能位于游戏目录内")
    version, inputs = identity(game), originals(game)
    lab = new_lab()
    populate(lab, version, inputs)
    require(identity(game) == version and originals(game) == inputs, "复制期间游戏资源发生变化")
    return lab


def status(lab):
    with exclusive(lab):
        version = inventory(lab)
        current = live_pair(lab, version)
        state_file = Transaction(lab).state
        state = load(state_file) if os.path.lexists(state_file) else None
        return {"phase": state["phase"] if state else "initial", "current": current,
                "original": current == original_pair(version),
                "pending": state["pending"]["id"] if state and state["pending"] else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("create").add_argument("game", type=Path)
    for action in ("install", "restore", "rollback", "recover", "status"):
        command = commands.add_parser(action)
        command.add_argument("simulation", help="仅接受 sim- 开头的模拟库编号")
        if action == "install":
            command.add_argument("candidate", help="阶段 2A 的 run- 目录名")
    args = parser.parse_args()
    if args.operation == "create":
        print(create(args.game).name)
        return
    lab = LABS / args.simulation
    require(lab.name == args.simulation and lab.parent == LABS, "只接受模拟库编号")
    op = Transaction(lab)
    if args.operation == "install":
        run = ROOT / args.candidate
        require(run.name == args.candidate and run.name.startswith("run-") and run.parent == ROOT,
                "只接受阶段 2A 候选编号")
        print(op.install(run))
    elif args.operation != "status":
        print(getattr(op, args.operation)())
    print(json.dumps(status(lab), indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    main()
