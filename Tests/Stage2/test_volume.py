"""同卷工作区测试。所有路径都指向临时文件，模拟卷边界而不依赖 MacData。"""
import base64
from contextlib import closing
import errno
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts.stage2 import volume
from scripts.stage2.inputs import LAYERS
from scripts.stage2.inventory import resource_files
from scripts.stage2.simulation import populate, status
from scripts.stage2.rehearsal import existing_lab
from scripts.stage2.storage import checksum, fingerprint, load
from scripts.stage2.transaction import Transaction


class VolumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        disk = Path(tmp.name).resolve()
        work = disk / "mtga-zh-helper"
        game = disk / "SteamLibrary/steamapps/common/MTGA"
        self.enterContext(patch.multiple(volume, MOUNT=disk, WORK=work, GAME=game,
                                        BACKUPS=work/"backups", STAGING=work/"staging",
                                        HISTORY=work/"transactions"))
        self.mount = self.enterContext(patch.object(Path, "is_mount", return_value=True))
        for folder in (work, volume.BACKUPS, volume.HISTORY, volume.STAGING):
            folder.mkdir(mode=0o700)
        raw = game/"MTGA_Data/Downloads/Raw"
        raw.mkdir(parents=True)
        assets = []
        for k, prefix in LAYERS.items():
            path = raw / (prefix + "_" + "f"*32 + ".mtga")
            with closing(sqlite3.connect(path)) as db:
                if k == "card":
                    for lang in ("jaJP", "enUS"):
                        db.execute(f"CREATE TABLE Localizations_{lang}(LocId INT, Formatted INT,"
                                   " Loc TEXT, PRIMARY KEY(LocId,Formatted))")
                else:
                    db.execute("CREATE TABLE Loc(Key TEXT PRIMARY KEY,Bundle TEXT,enUS TEXT,jaJP TEXT)")
            assets.append(dict(Name=path.name, Length=path.stat().st_size,
                               sha256=base64.b64encode(bytes.fromhex(fingerprint(path))).decode()))
        (raw.parent/"Manifest_test.mtga").write_text(json.dumps({"Assets": assets}))
        self.version = {"game": str(game), "version": "1.0", "build": "42", "files": resource_files(game)}
        self.target = volume.BACKUPS / checksum(self.version)

    def capture(self):
        return volume.capture(self.version, lambda: None)

    def test_reuse_never_overwrites_or_repairs_a_corrupt_backup(self):
        files = self.capture()
        observed = {k: path.stat().st_ino for k, path in files.items()}
        self.assertEqual({k: p.stat().st_ino for k, p in self.capture().items()}, observed)
        self.assertEqual(load(self.target/"metadata.json")["version"], self.version)
        files["ui"].chmod(0o600)
        files["ui"].write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "备份损坏"):
            self.capture()
        self.assertEqual(files["ui"].read_bytes(), b"bad")

    def test_interrupted_capture_never_publishes_incomplete_pair(self):
        def stop():
            raise RuntimeError("游戏已启动")
        with self.assertRaisesRegex(RuntimeError, "游戏已启动"):
            volume.capture(self.version, stop)
        self.assertFalse(self.target.exists())
        self.assertEqual(len(self.capture()), 2)

    def test_missing_volume_or_symlink(self):
        self.mount.return_value = False
        with self.assertRaisesRegex(ValueError, "未挂载"):
            volume.workspace()
        self.mount.return_value = True
        volume.STAGING.rmdir()
        volume.STAGING.symlink_to(volume.GAME)
        with self.assertRaises(ValueError):
            volume.new_rehearsal()

    def test_no_real_destination_or_cross_volume_fallback(self):
        lab = volume.new_rehearsal()
        target = Path(self.version["files"]["card"]["path"])
        folder = lab/("tx-" + "a"*32)
        folder.mkdir()
        src = folder/"after-card"
        src.write_bytes(b"candidate")
        with self.assertRaisesRegex(ValueError, "演练库内"):
            volume.replace_replica(lab, src, target)
        with self.assertRaisesRegex(ValueError, "仅允许"):
            Transaction(volume.GAME).restore()
        dst = lab/"steamapps/common/MTGA/MTGA_Data/Downloads/Raw"/target.name
        dst.parent.mkdir(parents=True)
        dst.write_bytes(b"original")
        with patch("os.replace", side_effect=OSError(errno.EXDEV, "cross-device")), \
                self.assertRaises(OSError) as err:
            volume.replace_replica(lab, src, dst)
        self.assertEqual(err.exception.errno, errno.EXDEV)
        self.assertEqual(dst.read_bytes(), b"original")
        self.assertEqual(src.read_bytes(), b"candidate")
        expected = src.stat().st_ino
        volume.replace_replica(lab, src, dst)
        self.assertEqual(dst.stat().st_ino, expected)
        self.assertEqual(fingerprint(target), self.version["files"]["card"]["sha256"])

    def test_recovery_accepts_only_isolated_ids(self):
        lab = volume.new_rehearsal()
        self.assertEqual(existing_lab(lab.name), lab)
        for name in (str(lab), "../" + lab.name, str(volume.GAME), "backups", "sim-../.."):
            with self.assertRaisesRegex(ValueError, "只接受"):
                existing_lab(name)

    def test_disjoint_history_and_simulated_staging(self):
        backup = self.capture()
        lab = volume.new_rehearsal()
        inputs = {k: (p, fingerprint(p)) for k,p in backup.items()}
        populate(lab, self.version, inputs, {p.name: 0o600 for p in backup.values()})
        op = Transaction(lab)
        self.assertEqual(op.history, volume.HISTORY/lab.name)
        self.assertTrue(status(lab)["original"])
        self.assertFalse((lab/"state.json").exists())
