"""模拟库和同卷备份的文件操作。正式游戏目录不得作为写入目标。"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import uuid

from .inputs import ROOT, digest, require

LABS = ROOT / "simulations"


def new_lab():
    require(LABS.resolve() == LABS, "模拟目录不能经过链接")
    LABS.mkdir(mode=0o700, parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=LABS, prefix="sim-"))


def directory(path):
    require(path.resolve(strict=True) == path and path.is_dir(), f"目录不存在或含链接：{path}")
    return path


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.resolve() == path,
            f"拒绝链接或非普通文件：{path}")
    return info


def fingerprint(path):
    before = regular(path)
    sha = digest(path)
    after = regular(path)
    require((before.st_ino, before.st_mtime_ns, before.st_size) ==
            (after.st_ino, after.st_mtime_ns, after.st_size), f"校验期间文件变化：{path.name}")
    return sha


def sync_dir(folder):
    fd = os.open(directory(folder), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def exclusive(lab):
    if lab.parent != LABS:
        from .volume import validate_lab
        validate_lab(lab)
    require(lab.name.startswith("sim-"), "仅允许模拟库")
    fd = os.open(directory(lab), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("此模拟库已有维护任务") from exc
        yield
    finally:
        os.close(fd)


def copy_checked(src, dst, expected, mode=0o400):
    regular(src)
    directory(dst.parent)
    with src.open("rb") as reader, dst.open("xb") as writer:
        shutil.copyfileobj(reader, writer, 1024**2)
        writer.flush()
        os.fchmod(writer.fileno(), mode)
        os.fsync(writer.fileno())
    require(fingerprint(dst) == expected, f"副本 SHA-256 不符：{dst.name}")


def checksum(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def save(path, record):
    """先同步完整的新记录，再整体切换。校验和只用于发现意外损坏。"""
    directory(path.parent)
    temp = path.with_name("." + uuid.uuid4().hex)
    with temp.open("x", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump({"sha256": checksum(record), "data": record}, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
    sync_dir(path.parent)


def load(path):
    regular(path)
    envelope = json.loads(path.read_bytes())
    require(envelope["sha256"] == checksum(envelope["data"]), f"{path.name} 记录校验失败")
    return envelope["data"]
