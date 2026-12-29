"""同卷检查和阶段 2D 的隔离演练。正式目录仅作为只读来源。"""
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

from .inputs import LAYERS, require
from .storage import checksum, copy_checked, directory, fingerprint, load, regular, save, sync_dir

MOUNT = Path("/Volumes/MacData")
# 旧演练工作区仅供开发，正式安装由助手传入并再次核对 Steam 清单。
GAME = Path(os.environ.get("MTGA_HELPER_GAME") or
            Path.home()/"Library/Application Support/Steam/steamapps/common/MTGA")
WORK = MOUNT / "mtga-zh-helper"
BACKUPS = WORK / "backups"
HISTORY = WORK / "transactions"
STAGING = WORK / "staging"


def same_volume(*folders):
    devices = {directory(p).stat().st_dev for p in folders}
    require(len(devices) == 1, "必须位于同一卷，禁止跨卷替换")
    return devices.pop()


def transaction_parent(game):
    """只读检查游戏同级的临时文件位置，拒绝覆盖或清理中断现场。"""
    parent = game.parent
    require(parent.name == "common" and parent.parent.name == "steamapps",
            "临时文件位置必须是 Steam 的 common 目录")
    raw = game / "MTGA_Data/Downloads/Raw"
    same_volume(parent, game, raw)
    require(not any(p.name.casefold().startswith(".mtga-cn-") for p in parent.iterdir()),
            "游戏同级目录有未处理的 mtga-zh-helper 临时文件，请先检查并恢复事务")
    return parent


def workspace():
    # 卷缺失时绝不在系统盘补建挂载点，也不跟随软链接。
    require(directory(MOUNT).is_mount(), "MacData 未挂载")
    for path in (WORK, BACKUPS, HISTORY, STAGING):
        info = directory(path).stat()
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "工作目录权限异常")
    return same_volume(MOUNT, WORK, BACKUPS, HISTORY, STAGING)


def rehearsal(lab):
    return lab.parent == STAGING and re.fullmatch(r"sim-[a-z0-9_]{8}", lab.name) is not None


def new_rehearsal():
    workspace()
    lab = Path(tempfile.mkdtemp(dir=STAGING, prefix="sim-"))
    require(rehearsal(lab), "模拟库编号异常")
    (HISTORY / lab.name).mkdir(mode=0o700)
    sync_dir(HISTORY)
    sync_dir(STAGING)
    return lab


def validate_lab(lab):
    require(rehearsal(lab), "仅允许指定工作区内的演练目标")
    workspace()
    same_volume(STAGING, lab, HISTORY / lab.name)


def original_version(version):
    """用模拟库的资源身份查找同版本纯净备份，绝不把这里返回的路径用作替换目标。"""
    files = {}
    for k in LAYERS:
        row = version["files"][k]
        real = GAME / "MTGA_Data/Downloads/Raw" / Path(row["path"]).name
        files[k] = {**row, "path": str(real)}
    return {"game": str(GAME), "version": version["version"], "build": version["build"], "files": files}


def backup_files(version):
    workspace()
    folder = directory(BACKUPS / checksum(version))
    same_volume(BACKUPS, folder)
    meta = load(folder / "metadata.json")
    require(meta["version"] == version and meta["kind"] == "pristine-v1", "备份身份不匹配")
    sources = {}
    for k, row in version["files"].items():
        p = folder / Path(row["path"]).name
        require(regular(p).st_size == row["bytes"] and fingerprint(p) == row["sha256"],
                f"纯净备份损坏：{k}，保留现场")
        sources[k] = p
    return sources


def capture(version, recheck):
    """在持锁且已过预检时调用。先在同卷暂存，校验完整的一对文件，再发布备份目录。"""
    from .merge import check, readonly

    require(version == original_version(version), "只接受指定游戏的资源基线")
    workspace()
    target = BACKUPS / checksum(version)
    if os.path.lexists(target):
        recheck()
        return backup_files(version)
    rows = version["files"]
    require(shutil.disk_usage(STAGING).free > sum(r["bytes"] for r in rows.values()) + 16*1024**2,
            "纯净备份空间不足")
    tmp = Path(tempfile.mkdtemp(dir=STAGING, prefix="capture-"))
    modes = {}
    for k, row in rows.items():
        src = Path(row["path"])
        same_volume(src.parent, tmp, BACKUPS)
        modes[k] = stat.S_IMODE(regular(src).st_mode) & 0o777
        dst = tmp / src.name
        copy_checked(src, dst, row["sha256"])
        require(regular(dst).st_size == row["bytes"], "纯净备份长度不匹配")
        with readonly(dst) as db:
            check(db, k)
    save(tmp / "metadata.json", {"kind": "pristine-v1", "version": version, "modes": modes,
                                 "created": datetime.now(timezone.utc).isoformat()})
    recheck()
    workspace()
    require(not os.path.lexists(target), "已有备份，停止发布")
    tmp.rename(target)
    sync_dir(BACKUPS)
    sync_dir(STAGING)
    return backup_files(version)


def replace_replica(lab, staged, destination):
    """只在演练库中切换已校验的文件。不提供复制后删除的跨卷降级路径。"""
    from .storage import LABS

    require(lab.parent == LABS or rehearsal(lab), "拒绝非模拟库")
    require(destination.parent == lab / "steamapps/common/MTGA/MTGA_Data/Downloads/Raw"
            and staged.parent.parent == lab and re.fullmatch(r"tx-[0-9a-f]{32}", staged.parent.name),
            "只允许演练库内的暂存文件和 Raw 目标")
    if rehearsal(lab):
        validate_lab(lab)
    device = same_volume(lab, staged.parent, destination.parent)
    src, old = regular(staged), regular(destination)
    require(src.st_dev == old.st_dev == device, "文件不在同一卷")
    os.replace(staged, destination)
    require(os.path.samestat(src, regular(destination)), "原子替换后文件身份异常")
