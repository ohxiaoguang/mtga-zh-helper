"""真实预检的离线回归。只使用合成的 Steam 树和进程探针返回值。"""
from contextlib import closing
import base64
import json
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.stage2 import preflight, safety, volume
from scripts.stage2.inputs import LAYERS
from scripts.stage2.storage import fingerprint


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        apps = self.root / "外置 盘/steamapps"
        self.game = apps / "common/MTGA"
        self.downloads = self.game / "MTGA_Data/Downloads"
        self.raw = self.downloads / "Raw"
        self.raw.mkdir(parents=True)
        contents = self.game / "MTGA.app/Contents"
        (contents / "MacOS").mkdir(parents=True)
        binary = contents / "MacOS/MTGA"
        binary.touch(mode=0o700)
        (contents / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "com.wizards.mtga", "CFBundleExecutable": "MTGA",
            "CFBundleShortVersionString": "1.23.4"}))
        self.acf = apps / "appmanifest_2141910.acf"
        self.fields = dict(appid="2141910", StateFlags="4", installdir="MTGA", buildid="123",
                           TargetBuildID="123", BytesToDownload="5", BytesDownloaded="5",
                           BytesToStage="3", BytesStaged="3", StagingSize="0",
                           ScheduledAutoUpdate="0", UpdateResult="0")
        self.write_acf()
        assets = []
        for k, prefix in LAYERS.items():
            path = self.raw / (prefix + "_" + "0"*32 + ".mtga")
            with closing(sqlite3.connect(path)) as db:
                if k == "card":
                    for lang in ("jaJP", "enUS"):
                        db.execute(f"CREATE TABLE Localizations_{lang}(LocId INT, Formatted INT,"
                                   "Loc TEXT, PRIMARY KEY(LocId,Formatted))")
                else:
                    db.execute("CREATE TABLE Loc(Key TEXT PRIMARY KEY, Bundle TEXT,enUS TEXT,jaJP TEXT)")
            assets.append(dict(Name=path.name, Length=path.stat().st_size,
                               sha256=base64.b64encode(bytes.fromhex(fingerprint(path))).decode()))
        self.manifest = self.downloads / "Manifest_sample.mtga"
        self.manifest.write_text(json.dumps({"Assets": assets}))

    def write_acf(self, **extra):
        pairs = "\n".join(f'"{k}" "{v}"' for k, v in {**self.fields, **extra}.items())
        self.acf.write_text('"AppState" {\n' + pairs + '\n"Nested" { "StateFlags" "4" }\n}')

    def observe(self, probe=None):
        with patch.object(preflight, "require_stopped", side_effect=probe), \
                patch.object(preflight, "QUIET_SECONDS", 0):
            return preflight.inspect(self.game, lock_folder=self.root)

    def test_unchanged_and_private_report(self):
        self.write_acf(LastOwner="private-owner")
        before = safety.snapshot(self.game)
        result = self.observe()
        self.assertTrue(result["passed"], result)
        self.assertEqual(before, safety.snapshot(self.game))
        self.assertNotIn("private-owner", json.dumps(result))
        self.assertIn("未执行", preflight.render(result))
        self.assertEqual(result["steam"]["staged"], 3)

    def test_steam_incomplete_or_unknown(self):
        for field in self.fields:
            with self.subTest(key=field):
                self.write_acf(**{field: "7"})
                with self.assertRaises(ValueError):
                    safety.steam_status(self.game)
        self.write_acf()
        text = self.acf.read_text()
        for malformed in (text[:-1], text.replace('"StateFlags" "4"', '', 1),
                          text.replace('"AppState" {', '"AppState" { "stateflags" "4"'), text+"?"):
            self.acf.write_text(malformed)
            self.assertFalse(self.observe()["passed"])

    def test_no_standalone_workspace_or_permanent_backup_budget(self):
        with patch.multiple(volume, GAME=self.game, MOUNT=self.root, WORK=self.root/"mtga-zh-helper"), \
                patch.object(Path, "is_mount", return_value=True):
            result = self.observe()
            self.assertTrue(result["passed"], result)
            self.assertFalse(volume.WORK.exists())
        self.assertEqual(list(self.game.parent.iterdir()), [self.game])
        sizes = [p.stat().st_size for p in self.raw.iterdir()]
        self.assertEqual(result["space"]["estimate"], sum(sizes)*2 + max(sizes) + 16*1024**2)
        self.assertEqual(result["space"]["temporary_parent"], str(self.game.parent))
        self.assertNotIn("backups", preflight.render(result))

    def test_pending_sibling_blocks_preflight_without_cleanup(self):
        marker = self.game.parent / ".mtga-cn-pending.json"
        marker.write_text("unknown")
        self.assertIn("未处理", self.observe()["error"])
        self.assertEqual(marker.read_text(), "unknown")
        marker.unlink()
        with patch.object(preflight.time, "sleep", side_effect=lambda _: marker.touch()):
            result = self.observe()
        self.assertEqual(result["step"], "结束复核")
        self.assertIn("未处理", result["error"])
        self.assertTrue(marker.exists())

    def test_cross_device_sibling_rejected(self):
        with patch.object(volume, "same_volume", side_effect=ValueError("禁止跨卷替换")) as check:
            self.assertIn("跨卷", self.observe()["error"])
        check.assert_called_once_with(self.game.parent, self.game, self.raw)

    def test_update_folders(self):
        for name in ("downloading", "temp"):
            folder = self.acf.parent / name / "2141910"
            folder.mkdir(parents=True)
            self.assertFalse(self.observe()["passed"])
            folder.rmdir()
        self.acf.with_suffix(".acf.tmp").touch()
        self.assertFalse(self.observe()["passed"])

    def test_temporary_files_and_ambiguous_manifest(self):
        bundle = self.downloads/"AssetBundle"
        bundle.mkdir()
        for p in (bundle/"x.part", self.raw/"x.mtga-wal", self.raw/"x.mtga-shm", bundle/"y.tmp"):
            p.touch()
            self.assertFalse(self.observe()["passed"])
            p.unlink()
        (self.downloads/"Manifest_duplicate.mtga").write_bytes(self.manifest.read_bytes())
        self.assertFalse(self.observe()["passed"])

    def test_changed_content_or_side_effect_during_observation(self):
        with patch.object(preflight.time, "sleep", side_effect=lambda _: (self.raw/"extra").touch()):
            result = self.observe()
        self.assertIn("变化", result["error"])
        path = next(self.raw.glob("*.mtga"))
        with path.open("r+b") as stream:
            stream.write(b"changed")
        self.assertIn("清单不符", self.observe()["error"])

    def test_process_appears_or_steam_changes(self):
        result = self.observe([None, None, RuntimeError("游戏已启动")])
        self.assertFalse(result["passed"])
        self.assertIn("游戏已启动", result["error"])
        with patch.object(preflight.time, "sleep", side_effect=lambda _: self.write_acf(buildid="124")):
            self.assertFalse(self.observe()["passed"])

    def test_final_recheck_catches_mutation(self):
        def during_check(*args):
            (self.downloads/"new_asset").touch()
            return ["x"]
        with patch.object(preflight, "check", side_effect=during_check):
            result = self.observe()
        self.assertFalse(result["passed"])
        self.assertEqual(result["step"], "结束复核")

    def test_insufficient_space(self):
        with patch.object(preflight.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            result = self.observe()
        self.assertFalse(result["passed"])
        self.assertIn("空间不足", result["error"])

    def test_probe_fails_closed(self):
        with patch.object(safety, "HELPER", self.acf), patch.object(safety.subprocess, "run") as command:
            for rc, payload in [(1, ""), (0, "{}"), (0, '{"bundle":false,"executable":0}'),
                                (0, '{"bundle":true,"executable":false}'),
                                (0, '{"bundle":false,"executable":true}')]:
                command.return_value = subprocess.CompletedProcess([], rc, payload, "probe")
                with self.assertRaises((ValueError, RuntimeError)):
                    safety.require_stopped()

    def test_lock_busy_replaced_or_symlink(self):
        path = self.root/"launcher.lock"
        with self.assertRaises(ValueError), safety.maintenance_lock(self.root):
            result = self.observe()
            self.assertFalse(result["passed"])
            self.assertIn("持锁", result["error"])
            path.unlink()
            path.touch(mode=0o600)
        path.unlink()
        path.symlink_to(self.acf)
        self.assertFalse(self.observe()["passed"])
