"""仅生成和验证 sharedassets0.assets 的本地候选。不会安装。"""
import os
import warnings

import UnityPy
from UnityPy.exceptions import UnityVersionFallbackWarning

from .font_experiment import BASE, GAME, SHARED, SHASH, prepare
from .stage2.inputs import require
from .stage2.storage import fingerprint

STYLES = {
    299: ("Default", "W3", 0, 24.512, 17.44, 36, 28, 79),
    305: ("Title", "W6", 2, 25.088, 17.984, 69, 29, 86),
}


def schema():
    fonts, = (GAME/"MTGA_Data/Downloads/AssetBundle").glob("Fonts_*.mtga")
    require(fingerprint(fonts) == "5e5f1f1f8ac889e04d49514ba1d905b96551dc492a42e06191666e44ef0a5273",
            "外部类型信息来源变化")
    UnityPy.config.FALLBACK_UNITY_VERSION = "6000.3.14f1"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UnityVersionFallbackWarning)
        env = UnityPy.load(fonts.read_bytes())
    obj, = [o for o in env.objects if o.peek_name() == "Font_Default_JP_DynamicFallback"]
    return obj.serialized_type.node


def adapt(d, spec):
    kind, weight, index, cap, mean, texture, material, source = spec
    def ptr(pid):
        return {"m_FileID": 0, "m_PathID": pid}
    require(d["m_Name"] == f"Font_{kind}_JP_DynamicFallback" and d["m_AtlasPopulationMode"] == 1
            and d["m_AtlasTextures"] == [ptr(texture)] and d["m_Material"] == ptr(material)
            and d["m_SourceFontFile"] == ptr(source), "字体引用变化")
    require(not d["m_CharacterTable"] and not d["m_GlyphTable"] and not d["m_UsedGlyphRects"]
            and d["m_AtlasTextureIndex"] == 0 and d["m_AtlasWidth"] == d["m_AtlasHeight"] == 1024
            and d["m_FreeGlyphRects"] == [dict(m_X=0,m_Y=0,m_Width=1023,m_Height=1023)],
            "非空缓存或图集变化")
    # 本机 CoreText 32pt，保留 UI 的单行高度与材质留白。
    d["m_FaceInfo"].update(m_FamilyName="Hiragino Sans GB", m_StyleName=weight,
        m_FaceIndex=index, m_UnitsPerEM=1000, m_AscentLine=28.16, m_DescentLine=-3.84,
        m_LineHeight=32.0, m_CapLine=cap, m_MeanLine=mean,
        m_SuperscriptOffset=28.16, m_SubscriptOffset=-3.84)
    d.update(m_SourceFontFile=ptr(0), m_SourceFontFileGUID="", m_SourceFontFilePath="",
             m_AtlasPopulationMode=2, m_IsMultiAtlasTexturesEnabled=1)
    d["m_CreationSettings"].update(sourceFontFileGUID="", sourceFontFileName="", faceIndex=index)
    for entries in d["m_FontFeatureTable"].values():
        entries.clear()  # 旧日文字型的连字等索引不可复用


def generate(raw, styles=STYLES):
    node = schema()
    env = UnityPy.load(raw)
    objects = {o.path_id:o for o in env.objects}
    require(len(objects) == len(env.objects) == 418, "对象清单变化")
    expected = {}
    for pid, spec in styles.items():
        obj = objects[pid]
        tex = objects[spec[5]].read()
        require(tex.m_Width == tex.m_Height == 1, "已有图集缓存")
        tree = obj.read_typetree(nodes=node)
        original = obj.get_raw_data()
        obj.save_typetree(tree, nodes=node)
        require(obj.data == original, "类型树无法无损往返")
        adapt(tree, spec)
        obj.save_typetree(tree, nodes=node)
        expected[pid] = obj.data
    data = env.file.save()
    result = UnityPy.load(data)
    require(len(result.objects) == len(objects), "对象数量变化")
    for obj in result.objects:
        src = objects.pop(obj.path_id)
        require(obj.type == src.type and obj.get_raw_data() ==
                (expected[obj.path_id] if obj.path_id in expected else src.get_raw_data()),
                "对象或纹理数据不符")
        if obj.path_id in styles:
            d = obj.read_typetree(nodes=node)
            require(d["m_AtlasPopulationMode"] == 2 and d["m_SourceFontFile"]["m_PathID"] == 0
                    and d["m_FaceInfo"]["m_StyleName"] == styles[obj.path_id][1], "复读失败")
    return data


def generate_w6(current):
    # 从原始对象重建，要求现有 W3 配置可以逐字节复现。
    original = (BASE/"dynamic/original").read_bytes()
    require(generate(original) == current, "未识别的 W3 基线")
    styles = dict(STYLES)
    styles[299] = ("Default", *STYLES[305][1:5], *STYLES[299][5:])
    data = generate(original, styles)
    before = {o.path_id:o.get_raw_data() for o in UnityPy.load(current).objects}
    changed = [o.path_id for o in UnityPy.load(data).objects
               if before[o.path_id] != o.get_raw_data()]
    require(changed == [299], "字重对照影响其他对象")
    return data


def build_w6(old, new):
    with new.open("xb") as out:
        out.write(generate_w6(old.read_bytes()))


def build(old, new):
    with new.open("xb") as out:
        out.write(generate(old.read_bytes()))


if __name__ == "__main__":
    os.umask(0o077)
    old, new, meta = prepare(BASE/"dynamic", SHARED, SHASH, build)
    require(generate(old.read_bytes()) == new.read_bytes(), "候选复算不一致")
    print(meta)
