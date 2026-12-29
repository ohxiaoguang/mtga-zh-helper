"""用临时文件验证包外字体试装，不依赖 UnityPy 或游戏安装。"""
from contextlib import nullcontext
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import font_trial as trial
from scripts.stage2.storage import fingerprint


class FontTrialTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        folder = Path(tmp).resolve()
        target = folder / "game" / "Fonts"
        target.parent.mkdir()
        target.write_bytes(b"original")
        self.target = target
        self.orig = folder / "original"
        self.orig.write_bytes(b"original")
        self.new = folder / "candidate"
        self.new.write_bytes(b"patched")
        self.a = fingerprint(self.orig)
        self.b = fingerprint(self.new)
        self.enterContext(patch.multiple(
            trial, TARGET=target, ORIGINAL=self.a, maintenance_lock=lambda: nullcontext(lambda: None),
            transaction_parent=lambda _: folder, require_stopped=lambda: None,
            snapshot=lambda _: {}, steam_status=lambda _: {"build": "27298173"},
            resource_files=lambda _: {}, paths=lambda _: {}))
        self.enterContext(patch.object(trial.time, "sleep"))
        self.enterContext(patch("builtins.print"))

    def test_install_restore(self):
        trial.replace(self.new, self.a, self.b)
        self.assertEqual(fingerprint(self.target), self.b)
        trial.replace(self.orig, self.b, self.a)
        self.assertEqual(fingerprint(self.target), self.a)

    def test_game_appears(self):
        with patch.object(trial, "require_stopped", side_effect=[None, ValueError("running")]), \
             self.assertRaisesRegex(ValueError, "running"):
            trial.replace(self.new, self.a, self.b)
        self.assertFalse(list(self.orig.parent.glob(".mtga-cn-*")))
        self.assertEqual(fingerprint(self.target), self.a)

    def test_unknown_or_failed_replace(self):
        with self.assertRaises(ValueError):
            trial.replace(self.new, self.b, self.b)
        with patch.object(os, "replace", side_effect=OSError("failure")), self.assertRaises(OSError):
            trial.replace(self.new, self.a, self.b)
        self.assertEqual(fingerprint(self.target), self.a)

    def test_unrecognized_bundle(self):
        with self.assertRaisesRegex(ValueError, "基线"):
            trial.build(b"unexpected")
