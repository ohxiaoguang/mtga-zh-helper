"""每个游戏版本独立保管原版文件，创建后只读复用。"""
import os
from pathlib import Path
import tempfile

from .inputs import require
from .inventory import original_pair
from .storage import checksum, copy_checked, directory, fingerprint, load, save, sync_dir

BACKUPS = Path.home() / "Library/Application Support/mtga-zh-helper/Backups"
NAMES = {"card":"Raw_CardDatabase.mtga","ui":"Raw_ClientLocalization.mtga","font":"sharedassets0.assets"}


def location(version):
    # 同一 Build 也可能热更新资源。基线按资源摘要区分，移动游戏后仍可使用。
    return BACKUPS / version["build"] / version["version"] / checksum(original_pair(version))


def originals(version, font_hash, sources=None):
    folder = location(version)
    hashes = dict(original_pair(version), font=font_hash)
    manifest = dict(build=version["build"], version=version["version"], sha256=hashes)
    if not os.path.lexists(folder):
        require(sources is not None, "未找到对应的原版备份")
        folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory(folder.parent)
        with tempfile.TemporaryDirectory(dir=folder.parent) as work:
            temp = Path(work)
            for k,name in NAMES.items():
                copy_checked(sources[k], temp/name, hashes[k])
            save(temp/"manifest.json",manifest)
            sync_dir(temp)
            temp.rename(folder)
            sync_dir(folder.parent)
    directory(folder)
    require(load(folder/"manifest.json") == manifest, "原版备份与当前版本不匹配")
    result = {k:folder/name for k,name in NAMES.items()}
    require(all(fingerprint(p)==hashes[k] for k,p in result.items()), "原版备份损坏，已停止操作")
    return result
