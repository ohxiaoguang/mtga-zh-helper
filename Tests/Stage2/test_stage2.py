"""全部使用合成文本、临时 ZIP 和临时数据库。"""
from contextlib import closing
import io
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
import zipfile

from scripts.stage2.inputs import digest, extract, LAYERS
from scripts.stage2.match import ARENA, decide, english_match
from scripts.stage2.merge import merge, readonly, verify


class MatchTests(unittest.TestCase):
    def test_presentation_and_word_boundaries(self):
        self.assertEqual(english_match("<i>A</i>  B\r\nC", "A B\nC", True), "format")
        for a, b in [("a b", "ab"), ("10", "1"), ("a", "A"), ("é", "e"),
                     ("2<sup>X</sup>", "2X"), ("<i>x", "x"), ("a\nb", "a b"),
                     ("<sprite=2>x", "<sprite=3>x")]:
            self.assertEqual(english_match(a, b, True), "different")
        self.assertEqual(english_match("<i>A</i>", "A", False), "different")

    def test_arena_icon(self):
        for title in ["Example", "<nobr>Example</nobr>"]:
            self.assertEqual(decide(ARENA+title, "", "A-Example", "A-示例", True).value,
                             ARENA+"示例")
        self.assertEqual(decide(ARENA+"X", "", "A-X", "示例", True).reason, "controls")
        self.assertEqual(decide(ARENA+"X", "", "A-Y", "A-示例", True).reason, "different")

    def test_controls(self):
        for en, zh in [("{oB} x", "{oR}示例"), ("CARDNAME x", "示例"),
                       ("<link=A>x</link>", "<link=B>示例</link>"),
                       ("{0} {1}", "{1}示例{0}"), ("x {0}", "示例"), ("X", "示例<sprite=2>")]:
            self.assertEqual(decide(en, "", en, zh, False).reason, "controls")
        plural = "{2, plural, =1 {one} other {more}}"
        self.assertEqual(decide(plural, "", plural, "数量"+plural, True).reason, "complex")
        self.assertEqual(decide("{oU} x", "", "{oU} x", "{oU}示例", True).reason, "changed")

    def test_missing_and_placeholder(self):
        for zh, reason in [(None, "empty"), ("#示例", "invalid"), ("示例ア", "non_zh"),
                           ("A", "non_zh"), ("示例", "same")]:
            self.assertEqual(decide("A", "示例", "A", zh, True).reason, reason)
        self.assertEqual(decide(None, "", "A", "示例", True).reason, "no_source")
        self.assertEqual(decide("A", "", "A", "示例", False, False).reason, "bundle")


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.package = self.root / "test.zip"

    def archive(self, extra="never-run.exe"):
        with zipfile.ZipFile(self.package, "w") as z:
            for name in LAYERS.values():
                z.writestr(f"BepInEx/extras/{name}.mtga", b"0"*128)
            z.writestr(extra, b"placeholder")

    def test_only_two_entries(self):
        self.archive()
        extract(self.package, digest(self.package), self.root)
        self.assertEqual({p.name for p in self.root.iterdir()},
                         {"test.zip", "Raw_CardDatabase.mtga", "Raw_ClientLocalization.mtga"})

    def test_hash_and_bad_entries(self):
        self.archive()
        with self.assertRaisesRegex(ValueError, "摘要"):
            extract(self.package, "0"*64, self.root)
        link = zipfile.ZipInfo("symlink")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in ["../escape", "/absolute", "BepInEx/extras/raw_carddatabase.mtga", link]:
            self.archive(extra)
            with self.assertRaisesRegex(ValueError, "不安全"):
                extract(self.package, digest(self.package), self.root)

    def fixture(self, path, sql):
        with closing(sqlite3.connect(path)) as db:
            db.executescript(sql)
        return path

    def test_card_snapshot_and_verification(self):
        schema = """
        CREATE TABLE Localizations_enUS(LocId INT, Formatted INT, Loc TEXT, PRIMARY KEY(LocId,Formatted));
        CREATE TABLE Localizations_jaJP(LocId INT, Formatted INT, Loc TEXT, PRIMARY KEY(LocId,Formatted));
        CREATE TABLE Cards(GrpId INT PRIMARY KEY, TitleId INT, ExpansionCode TEXT, FlavorTextId INT);
        INSERT INTO Cards VALUES (1, 1, 'T', 0);
        INSERT INTO Localizations_enUS VALUES (1,1,'X');
        """
        mac = self.fixture(self.root/"mac", schema + """
        CREATE TABLE Abilities(TextId INT);
        INSERT INTO Localizations_jaJP VALUES (1,1,'ア'), (1,0,'イ');
        """)
        source = self.fixture(self.root/"win", schema + """
        INSERT INTO Localizations_jaJP VALUES (1,1,'示例'), (2,1,'额外');
        """)
        original = digest(mac)
        dest = self.root/"out"
        report = merge(mac, source, dest, "card", io.StringIO(), io.StringIO())
        self.assertEqual(report["package_only"], 1)
        with readonly(dest) as db:
            self.assertEqual(db.execute("SELECT * FROM Localizations_jaJP ORDER BY Formatted").fetchall(),
                             [(1,0,"イ"), (1,1,"示例")])
            self.assertEqual(db.execute("SELECT FlavorTextId FROM Cards").fetchone(), (0,))
        with self.assertRaises(FileExistsError):
            merge(mac, source, mac, "card", io.StringIO(), io.StringIO())
        self.assertEqual(digest(mac), original)
        self.fixture(dest, "UPDATE Cards SET FlavorTextId=1;")
        with readonly(mac) as a, readonly(dest) as b, self.assertRaisesRegex(ValueError, "计划外"):
            verify(a, b, "card", {(1,1): "示例"})

    def test_ui_english_drift_and_other_columns(self):
        schema = "CREATE TABLE Loc(Key TEXT PRIMARY KEY, Bundle TEXT, enUS TEXT, jaJP TEXT, frFR TEXT);"
        mac = self.fixture(self.root/"mac", schema + """
        INSERT INTO Loc VALUES ('a','x','2026','ア',NULL), ('b','x','Yes','イ','oui');
        """)
        win = self.fixture(self.root/"win", schema + """
        INSERT INTO Loc VALUES ('a','x','2025','旧版',NULL), ('b','x','Yes','确定',NULL);
        """)
        dest = self.root/"out"
        merge(mac, win, dest, "ui", io.StringIO(), io.StringIO())
        with readonly(dest) as db:
            self.assertEqual(db.execute("SELECT jaJP,frFR FROM Loc ORDER BY Key").fetchall(),
                             [("ア",None), ("确定","oui")])
        self.fixture(dest, "UPDATE Loc SET frFR='' WHERE Key='a';")
        with readonly(mac) as a, readonly(dest) as b, self.assertRaisesRegex(ValueError, "计划外"):
            verify(a, b, "ui", {("b",): "确定"})
