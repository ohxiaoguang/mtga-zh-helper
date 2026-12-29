"""仅在临时目录验证字体映射及可逆替换。"""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts import font_experiment as fx


class MappingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = root / "backup"
        self.target = root / "game/Loc"
        self.target.parent.mkdir()
        db = sqlite3.connect(self.target)
        db.execute("CREATE TABLE Loc(Key TEXT PRIMARY KEY,Bundle TEXT,enUS TEXT,jaJP TEXT)")
        db.executemany("INSERT INTO Loc VALUES(?,NULL,'abc',?)",
                       [(k,k+"_JP") for k in fx.KEYS] + [("other","中文")])
        db.commit()
        db.close()
        self.enterContext(patch.object(fx,"GAME",self.target.parent))
        self.enterContext(patch.object(fx,"require_stopped"))
        self.old, self.new, self.meta = fx.prepare(self.folder,self.target,
                                                  fx.fingerprint(self.target),fx.mapping)

    def switch(self, action):
        return fx.switch(self.folder,self.target,self.meta,action,lambda: None)

    def test_repeated(self):
        for action, result in zip(["install","install","restore","restore"],
                                  ["candidate","unchanged","original","unchanged"]):
            self.assertEqual(self.switch(action), result)
        self.assertEqual(self.target.read_bytes(), self.old.read_bytes())

    def test_crash_after_rename(self):
        with patch.object(fx, "sync_dir", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.switch("install")
        self.assertEqual(self.target.read_bytes(), self.new.read_bytes())
        self.assertEqual(self.switch("recover"), "original")
        self.assertEqual(self.switch("recover"), "idle")

    def test_wrong_version(self):
        with patch.object(fx, "BUILD","other"), self.assertRaises(ValueError):
            fx.prepare(self.folder,self.target,self.meta["original"],fx.mapping)

    def test_unknown(self):
        self.target.write_bytes(b"unknown")
        with self.assertRaises(ValueError):
            self.switch("restore")
        self.assertEqual(self.target.read_bytes(), b"unknown")

    def test_generic_round_trip(self):
        folder = self.folder.parent / "generic"
        old, new, meta = fx.prepare(folder,self.target,self.meta["original"],fx.generic_mapping)
        fx.audit_sql(old,new,"")
        with self.assertRaises(ValueError):
            fx.audit_sql(old,new)
        fx.switch(folder,self.target,meta,"install",lambda: None)
        with fx.readonly(self.target) as db:
            self.assertEqual(dict(db.execute("SELECT Key,jaJP FROM Loc")),
                             {**{k:k for k in fx.KEYS},"other":"中文"})
        fx.switch(folder,self.target,meta,"restore",lambda: None)
        self.assertEqual(self.target.read_bytes(),old.read_bytes())

    def test_verified_rejects_other_modes(self):
        with self.assertRaisesRegex(ValueError, "仅允许已验证"):
            fx.run("install", dynamic=True, w6=True, verified=True)
