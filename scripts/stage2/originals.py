"""按版本及资源摘要保存原版，兼容未压缩的历史备份。"""
from contextlib import nullcontext
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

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
