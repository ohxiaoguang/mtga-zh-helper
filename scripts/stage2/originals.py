"""按版本及资源摘要保存原版，兼容未压缩的历史备份。"""
from contextlib import nullcontext
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zlib

from .inputs import require
from .inventory import original_pair
from .storage import checksum, directory, fingerprint, load, regular, save, sync_dir

BACKUPS = Path.home() / "Library/Application Support/mtga-zh-helper/Backups"
NAMES = {"card":"Raw_CardDatabase.mtga","ui":"Raw_ClientLocalization.mtga","font":"sharedassets0.assets"}


def location(version):
    # 同一 Build 也可能热更新资源。基线按资源摘要区分，移动游戏后仍可使用。
    return BACKUPS / version["build"] / version["version"] / checksum(original_pair(version))


def write_archive(folder, manifest, sources):
    for key, name in NAMES.items():
        regular(sources[key])
        with sources[key].open("rb") as src, (folder/(name+".gz")).open("xb") as dst:
            with gzip.GzipFile(filename="", mode="wb", fileobj=dst, compresslevel=6, mtime=0) as stream:
                shutil.copyfileobj(src, stream, 1024**2)
            dst.flush()
            os.fchmod(dst.fileno(), 0o400)
            os.fsync(dst.fileno())
    save(folder/"manifest.json", dict(manifest, compression="gzip"))


def verify(folder, manifest, output=None):
    """按原始内容校验，只有安装或恢复时才将解压结果写到事务临时目录。"""
    directory(folder)
    record = load(folder/"manifest.json")
    result = {}
    if record == manifest:
        result = {k:folder/name for k,name in NAMES.items()}
        require(all(fingerprint(p)==manifest["sha256"][k] for k,p in result.items()), "原版备份损坏")
        return result
    require(record == dict(manifest, compression="gzip"), "原版备份与当前版本不匹配")
    for key, name in NAMES.items():
        path = folder/(name+".gz")
        regular(path)
        sha = hashlib.sha256()
        if output is not None:
            result[key] = directory(output)/name
        with gzip.open(path, "rb") as src, (result[key].open("xb") if output else nullcontext()) as dst:
            while chunk := src.read(1024**2):
                sha.update(chunk)
                if dst:
                    dst.write(chunk)
        require(sha.hexdigest() == manifest["sha256"][key], "原版备份损坏")
    return result


def originals(version, font_hash, sources=None, *, output=None):
    folder = location(version)
    hashes = dict(original_pair(version), font=font_hash)
    manifest = dict(build=version["build"], version=version["version"], sha256=hashes)
    if os.path.lexists(folder):
        return verify(folder, manifest, output)
    require(sources is not None, "未找到对应的原版备份")
    require(folder.parent.resolve() == folder.parent, "备份路径含链接")
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory(folder.parent)
    with tempfile.TemporaryDirectory(dir=folder.parent) as work:
        temp = Path(work)
        write_archive(temp, manifest, sources)
        result = verify(temp, manifest, output)
        temp.rename(folder)
        sync_dir(folder.parent)
        return result


def backup_bytes():
    if not os.path.lexists(BACKUPS):
        return 0
    total = 0
    for root, _, files in directory(BACKUPS).walk():
        for name in files:
            info = (root/name).lstat()
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def folders():
    for build in directory(BACKUPS).iterdir():
        if not re.fullmatch("[0-9]+", build.name) or build.is_symlink() or not build.is_dir():
            continue
        for version in build.iterdir():
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version.name) or version.is_symlink() or not version.is_dir():
                continue
            for folder in version.iterdir():
                if re.fullmatch("[0-9a-f]{64}", folder.name) and not folder.is_symlink() and folder.is_dir():
                    yield folder


def contents(folder, compressed):
    # 仅删除助手明确管理的文件，保留含额外文件或链接的目录。
    names = {name + (".gz" if compressed else "") for name in NAMES.values()} | {"manifest.json"}
    require({p.name for p in directory(folder).iterdir()} == names, "备份目录含未知文件")
    files = {}
    for name in names:
        info = regular(folder/name)
        files[name] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return files


def migrate(folder, manifest, sources, guard):
    import ctypes
    before = contents(folder, False)
    with tempfile.TemporaryDirectory(dir=folder.parent) as work:
        temp = Path(work)
        write_archive(temp, manifest, sources)
        verify(temp, manifest)
        guard()
        require(contents(folder, False) == before, "原版备份已变化")
        # macOS 的 RENAME_SWAP 原子交换两个完整目录，中断时原路径仍可恢复。
        swap = ctypes.CDLL(None, use_errno=True).renamex_np
        swap.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        if swap(os.fsencode(temp), os.fsencode(folder), 0x00000002):
            raise OSError(ctypes.get_errno(), "系统无法交换备份目录")
        sync_dir(folder.parent)


def historical(folder):
    record = load(directory(folder)/"manifest.json")
    hashes = record["sha256"]
    require(set(hashes) == set(NAMES) and all(re.fullmatch("[0-9a-f]{64}", v) for v in hashes.values())
            and folder.name == checksum({k:hashes[k] for k in ("card","ui")}), "备份摘要与目录不符")
    manifest = dict(build=folder.parent.parent.name, version=folder.parent.name, sha256=hashes)
    before = contents(folder, "compression" in record)
    verify(folder, manifest)
    return before


def cleanup(version, font_hash, guard):
    current = location(version)
    manifest = dict(build=version["build"], version=version["version"],
                    sha256=dict(original_pair(version), font=font_hash))
    require(os.path.lexists(current), "缺少当前版本备份，已停止清理")
    compressed = "compression" in load(directory(current)/"manifest.json")
    protected = contents(current, compressed)
    sources = verify(current, manifest)
    require(contents(current, compressed) == protected, "校验期间备份已变化")
    if sources:
        migrate(current, manifest, sources, guard)
        protected = contents(current, True)
    removed = skipped = 0
    for folder in list(folders()):
        if folder.samefile(current):
            continue
        try:
            before = historical(folder)
        except (OSError, ValueError, KeyError, TypeError, EOFError, zlib.error):
            skipped += 1
            continue
        guard()
        require(contents(current, True) == protected, "当前备份已变化，停止清理")
        require(contents(folder, any(n.endswith(".gz") for n in before)) == before,
                "历史备份已变化，停止清理")
        for name in before:
            (folder/name).unlink()
        folder.rmdir()
        removed += 1
        for parent in (folder.parent, folder.parent.parent):
            if not any(parent.iterdir()):
                parent.rmdir()
    return f"已保留当前压缩备份，清理 {removed} 套旧备份" + (f"，跳过 {skipped} 套异常备份" if skipped else "")
