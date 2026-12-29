"""复用模拟 Steam 树，绝不操作正式库。"""
from contextlib import closing
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch

import test_preflight
from scripts.stage2 import install, volume
from scripts.stage2.storage import fingerprint


class InstallTests(unittest.TestCase):
    def setUp(self):
        fixture = test_preflight.PreflightTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.game = fixture.game
        run = fixture.root / "run-test"
        run.mkdir()
        self.enterContext(patch.object(volume, "GAME", self.game))
        self.enterContext(patch.object(volume, "MOUNT", fixture.root))
        self.enterContext(patch.object(type(self.game), "is_mount", return_value=True))
        self.enterContext(patch.object(install, "require_stopped"))
        self.files = install.resource_files(self.game)
        outputs = {}
        for k, path in install.paths({"files": self.files}).items():
            dst = run / path.name
            shutil.copyfile(path, dst)
            with closing(sqlite3.connect(dst)) as db:
                db.execute("PRAGMA user_version=10")
            outputs[k] = fingerprint(dst)
        self.enterContext(patch.multiple(install, RUN=run, OUTPUT=outputs))
        self.tx = self.fresh()

    def fresh(self):
        return install.Installation(lambda: None, install.snapshot(self.game),
                                    install.steam_status(self.game), self.files)

    def clean(self, expected):
        self.assertEqual(self.tx.current(), expected)
        self.assertEqual(list(self.game.parent.iterdir()), [self.game])

    def test_success(self):
        self.assertEqual(self.tx.apply(), "installed")
        self.clean(install.OUTPUT)

    def test_second_replace_failure(self):
        replace = os.replace
        def fail(src, dst):
            if dst == self.tx.targets["ui"]:
                raise OSError(28, "full")
            replace(src, dst)
        with patch("os.replace", side_effect=fail), self.assertRaises(OSError):
            self.tx.apply()
        self.clean(self.tx.before)

    def interrupt(self):
        swap = self.tx.swap
        def stop(*args):
            swap(*args)
            raise SystemExit
        with patch.object(self.tx, "swap", side_effect=stop), self.assertRaises(SystemExit):
            self.tx.apply()

    def test_interrupted_before_commit(self):
        self.interrupt()
        self.assertEqual(self.fresh().recover(), "rolled-back")
        self.clean(self.tx.before)

    def test_unknown_preserved(self):
        self.interrupt()
        self.tx.targets["ui"].write_bytes(b"unknown")
        with self.assertRaisesRegex(ValueError, "未知库"):
            self.fresh().recover()
        self.assertTrue(self.tx.pending.exists())
        self.assertEqual(self.tx.targets["ui"].read_bytes(), b"unknown")

    def test_interrupted_after_commit(self):
        with patch.object(self.tx, "recover", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.tx.apply()
        self.assertEqual(self.fresh().recover(), "installed")
        self.clean(install.OUTPUT)
