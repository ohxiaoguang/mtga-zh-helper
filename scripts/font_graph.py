"""读取本机两个独立的字体引用图，只输出资源标识及汇总。"""
import json
import struct

import UnityPy

from .font_dynamic import schema
from .font_experiment import GAME, DATA, KEYS
from .stage2.inputs import require
from .stage2.inventory import paths, resource_files
from .stage2.merge import readonly


def graph():
    node = schema()
    bundles = GAME / "MTGA_Data/Downloads/AssetBundle"
    names = ["resources.assets", "sharedassets0.assets"]
    sources = [DATA / name for name in names]
    for prefix in ("Fonts", "Bucket_Card.FieldFont_0", "Bucket_Card.FieldFont_1",
                   "Bucket_Card.FontMaterialSettings_0"):
        src, = bundles.glob(prefix+"_*.mtga")
        sources.append(src)
    table, owners = {}, {}
    for src in sources:
        env = UnityPy.load(src.read_bytes())
        for obj in env.objects:
            file = obj.assets_file
            name = src.name if src.parent == DATA else file.name
            owners[id(file)] = name
            table[name, obj.path_id] = obj
        print(src.name, name, len(env.objects))

    def ref(obj, pointer):
        index, pid = pointer["m_FileID"], pointer["m_PathID"]
        file = obj.assets_file
        key = file.externals[index-1].path.split("/")[-1] if index else owners[id(file)]
        dst = table.get((key, pid))
        return [index, pid, key, dst.peek_name() if dst else None]

    ui = paths({"files":resource_files(GAME)})["ui"]
    with readonly(ui) as db:
        print("jaJP", db.execute("SELECT Key,jaJP FROM Loc WHERE Key IN (?,?)", KEYS).fetchall())
    for (file, pid), obj in table.items():
        name = obj.peek_name() or ""
        if name == "LocLibraryData":
            for row in json.loads(obj.read().m_Script):
                if row["Key"] in KEYS:
                    print(name,row["Key"],[v for v in row["Translations"] if v["Language"]=="ja-JP"])
        if name == "TMP Settings":
            fid, dest = struct.unpack_from("<iq", obj.get_raw_data(), 100)
            require((fid,dest)==(3,313), "TMP 配置布局变化")
            print(name, ref(obj,dict(m_FileID=fid,m_PathID=dest)))
        if name.endswith("_CS") or "chinese" in name.lower():
            print("中文候选",file,pid,name)
        if obj.type.name != "MonoBehaviour" or not any(name == k+s for k in KEYS
                for s in ("","_JP","_DynamicFallback","_JP_DynamicFallback")):
            continue
        d = obj.read_typetree(nodes=node)
        print(file,pid,name,d["m_FaceInfo"]["m_FamilyName"],d["m_AtlasPopulationMode"],
              len(d["m_CharacterTable"]), "字体回退", [ref(obj,r) for r in d["m_FallbackFontAssetTable"]],
              "材质",ref(obj,d["m_Material"]),"图集",ref(obj,d["m_AtlasTextures"][0]))


if __name__ == "__main__":
    graph()
