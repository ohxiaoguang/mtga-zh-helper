"""仅让内部日语标题与正文的汉字走已验证的冬青黑体回退。"""
from .stage2.inputs import require

RESOURCE_HASH = "f0576120f6e07de75abb7bdcc6e55264bf22fc9bf43bb4e47d5e9ce794d41e2c"
DYNAMIC_HASH = "98162fd70ccc011624beccbf6c0461a5cac34fd830c81902e11222b907fc48ab"
TARGETS = {2719: ("Font_Default_JP", 299), 2729: ("Font_Title_JP", 305)}


def route(tree, pid):
    name, fallback = TARGETS[pid]
    require(tree["m_Name"] == name and tree["m_AtlasPopulationMode"] == 0
            and tree["m_FallbackFontAssetTable"][0] == {"m_FileID":3, "m_PathID":fallback},
            "主字体或首选回退链变化")
    table = tree["m_CharacterTable"]
    # 仅移除静态字符查找项。保留原字形、纹理、材质、标点、假名与所有数字。
    tree["m_CharacterTable"] = [r for r in table if not 0x4e00 <= r["m_Unicode"] <= 0x9fff]


def generate(raw):
    from .font_dynamic import UnityPy, schema
    node = schema()
    env = UnityPy.load(raw)
    objects = {o.path_id:o for o in env.objects}
    require(len(objects) == len(env.objects) == 3881, "资源对象数量变化")
    expected = {}
    for pid in TARGETS:
        obj = objects[pid]
        tree = obj.read_typetree(nodes=node)
        original = obj.get_raw_data()
        obj.save_typetree(tree, nodes=node)
        require(obj.data == original, "无法无损解析主字体")
        route(tree, pid)
        require(len(tree["m_CharacterTable"]) == 407, "静态字表规模变化")
        expected[pid] = tree
        obj.save_typetree(tree, nodes=node)
    data = env.file.save()
    result = UnityPy.load(data)
    require(len(result.objects) == len(objects), "资源丢失")
    for obj in result.objects:
        src = objects.pop(obj.path_id)
        require(src.type == obj.type, "对象类型变化")
        if obj.path_id in TARGETS:
            require(obj.read_typetree(nodes=node) == expected[obj.path_id], "字表复验失败")
        else:
            require(src.get_raw_data() == obj.get_raw_data(), "非目标数据变化")
    return data


def build(old, new):
    with new.open("xb") as stream:
        stream.write(generate(old.read_bytes()))
