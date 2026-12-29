"""确认字体统一实验只影响汉字的静态查找。"""
import unittest
from scripts.font_uniform import route, TARGETS


class UniformTests(unittest.TestCase):
    def test_symbols_and_numbers_preserved(self):
        for pid, (name, fallback) in TARGETS.items():
            keep = "0９Aあ。！\ue001"
            tree = dict(m_Name=name, m_AtlasPopulationMode=0,
                        m_FallbackFontAssetTable=[dict(m_FileID=3, m_PathID=fallback)],
                        m_CharacterTable=[dict(m_Unicode=ord(c)) for c in "旅行陆行鸟"+keep])
            route(tree, pid)
            self.assertEqual("".join(chr(r["m_Unicode"]) for r in tree["m_CharacterTable"]), keep)

    def test_wrong_chain_must_stop(self):
        for file, obj in ((0,299), (3,305)):
            tree = dict(m_Name="Font_Default_JP", m_AtlasPopulationMode=0,
                        m_FallbackFontAssetTable=[dict(m_FileID=file, m_PathID=obj)],
                        m_CharacterTable=[dict(m_Unicode=ord("旅"))])
            with self.assertRaises(ValueError):
                route(tree, 2719)
            self.assertEqual(len(tree["m_CharacterTable"]), 1)
