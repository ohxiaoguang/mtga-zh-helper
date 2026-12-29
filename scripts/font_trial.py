"""本机包外字体试验。只处理已复核的 Fonts 包，不改清单和应用。"""
import argparse
import hashlib
import os
from pathlib import Path
import tempfile
import time
import warnings

from .stage2.inputs import ROOT, require
from .stage2.install import OUTPUT
from .stage2.inventory import resource_files, paths
from .stage2.safety import maintenance_lock, require_stopped, snapshot, steam_status
from .stage2.storage import copy_checked, directory, fingerprint, regular, sync_dir
from .stage2.volume import GAME, same_volume, transaction_parent

ORIGINAL = "5e5f1f1f8ac889e04d49514ba1d905b96551dc492a42e06191666e44ef0a5273"
NAME = "Fonts_3d5c6d46-43a235f58a0c74d2bd370b34ab9ca772.mtga"
TARGET = GAME / "MTGA_Data/Downloads/AssetBundle" / NAME
TRIAL = ROOT.parent / "font-trial"
STYLES = {"Font_Default_JP_DynamicFallback": ("DFMaruGothic Std W3", "W3"),
          "Font_Title_JP_DynamicFallback": ("Motoya Aporo Std", "W6")}


def adapt(tree):
    old, style = STYLES[tree["m_Name"]]
    face = tree["m_FaceInfo"]
    require(face["m_FamilyName"] == old and tree["m_AtlasPopulationMode"] == 1
            and tree["m_IsMultiAtlasTexturesEnabled"] == 1, "回退配置异常")
    face.update(m_FamilyName="Hiragino Sans GB", m_StyleName=style)
    tree["m_AtlasPopulationMode"] = 2


def build(data):
    require(hashlib.sha256(data).hexdigest() == ORIGINAL, "字体包基线不匹配")
    import UnityPy
    from UnityPy.exceptions import UnityVersionFallbackWarning
    UnityPy.config.FALLBACK_UNITY_VERSION = "6000.3.14f1"
    warnings.simplefilter("ignore", UnityVersionFallbackWarning)
    env = UnityPy.load(data)
    objects = {o.path_id: o for o in env.objects}
    require(len(objects) == len(env.objects) == 153, "资源数量异常")
    expected = {}
    for obj in objects.values():
        if obj.type.name == "MonoBehaviour" and obj.peek_name() in STYLES:
            tree = obj.read_typetree()
            adapt(tree)
            expected[obj.path_id] = tree
            obj.save_typetree(tree)
    require(len(expected) == 2 and {v["m_Name"] for v in expected.values()} == STYLES.keys(),
            "目标不唯一")
    output = env.file.save("original")
    result = UnityPy.load(output)
    require(result.file.files.keys() == env.file.files.keys(), "包内文件变化")
    for name, entry in env.file.files.items():
        if name.endswith(".resS"):
            require(entry.bytes == result.file.files[name].bytes, "纹理资源有变化")
    require(len(result.objects) == len(objects), "对象数量变化")
    for obj in result.objects:
        src = objects.pop(obj.path_id)
        require(src.type == obj.type, "类型变化")
        if obj.path_id in expected:
            require(obj.read_typetree() == expected[obj.path_id], "回退配置复读失败")
        else:
            require(obj.get_raw_data() == src.get_raw_data(), "非目标内容变化")
    return output


def prepare():
    directory(ROOT.parent)
    TRIAL.mkdir(mode=0o700, exist_ok=True)
    directory(TRIAL)
    original = TRIAL / "original"
    if not original.exists():
        require(fingerprint(TARGET) == ORIGINAL, "当前资源非原版")
        copy_checked(TARGET, original, ORIGINAL)
    candidate = build(original.read_bytes())
    out = TRIAL / "candidate"
    if not out.exists():
        with out.open("xb") as stream:
            stream.write(candidate)
            stream.flush()
            os.fsync(stream.fileno())
        sync_dir(TRIAL)
    digest = hashlib.sha256(candidate).hexdigest()
    require(fingerprint(out) == digest, "候选不匹配")
    print("候选复验通过", digest)
    return digest


def replace(source, before, after):
    with maintenance_lock() as lock:
        require_stopped()
        parent = transaction_parent(GAME)
        same_volume(parent, TARGET.parent)
        steam = steam_status(GAME)
        require(steam["build"] == "27298173", "构建变化")
        initial = snapshot(GAME)
        require(fingerprint(TARGET) == before and fingerprint(source) == after, "输入状态变化")
        if after != ORIGINAL:
            require(all(fingerprint(p) == OUTPUT[k] for k,p in
                        paths({"files": resource_files(GAME)}).items()), "汉化库已变化")
        mode = regular(TARGET).st_mode & 0o777
        time.sleep(5)
        fd, name = tempfile.mkstemp(dir=parent, prefix=".mtga-cn-font-")
        stage = Path(name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(source.read_bytes())
                stream.flush()
                os.fchmod(stream.fileno(), mode)
                os.fsync(stream.fileno())
            require(fingerprint(stage) == after and snapshot(GAME) == initial
                    and steam_status(GAME) == steam and fingerprint(TARGET) == before, "替换前状态变化")
            lock()
            require_stopped()
            os.replace(stage, TARGET)
            sync_dir(TARGET.parent)
            sync_dir(parent)
            require(fingerprint(TARGET) == after, "落盘复核失败，保留试验原件")
        finally:
            stage.unlink(missing_ok=True)
        print("已复核", TARGET.name, after)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "install", "restore"])
    args = parser.parse_args()
    os.umask(0o077)
    digest = prepare()
    if args.action == "install":
        replace(TRIAL / "candidate", ORIGINAL, digest)
    elif args.action == "restore":
        replace(TRIAL / "original", digest, ORIGINAL)
