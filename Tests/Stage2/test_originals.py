from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import maintenance

from scripts.stage2 import originals as store
from scripts.stage2.storage import fingerprint
import test_install


class OriginalsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(store, "BACKUPS", self.root/"Backups"))
        self.sources = {k:self.root/k for k in store.NAMES}
        for k,p in self.sources.items():
            p.write_bytes(k.encode())
        self.font = fingerprint(self.sources["font"])
        self.version = dict(build="42", version="1.2", files={
            k:dict(sha256=fingerprint(self.sources[k])) for k in ("card","ui")})

    def test_reuse_and_isolation(self):
        output = self.root/"raw"
        output.mkdir()
        saved = store.originals(self.version,self.font,self.sources,output=output)
        self.sources["ui"].write_bytes(b"changed")
        folder = store.location(self.version)
        self.assertFalse((folder/store.NAMES["ui"]).exists())
        restored = self.root/"restored"
        restored.mkdir()
        second = store.originals(self.version,self.font,self.sources,output=restored)
        self.assertEqual({k:p.read_bytes() for k,p in second.items()}, {k:k.encode() for k in store.NAMES})
        self.assertEqual(saved["ui"].read_bytes(),b"ui")
        for field in ("build","version"):
            with self.assertRaises(ValueError):
                store.originals(dict(self.version,**{field:"2"}),self.font)
        with self.assertRaises(ValueError):
            store.originals(self.version,"changed")

    def test_partial_and_corrupt(self):
        with self.assertRaises(ValueError):
            store.originals(self.version,"wrong",self.sources)
        self.assertFalse(store.location(self.version).exists())
        store.originals(self.version,self.font,self.sources)
        archive = store.location(self.version)/(store.NAMES["font"]+".gz")
        archive.chmod(0o600)
        archive.write_bytes(b"damaged")
        with self.assertRaises(OSError):
            store.originals(self.version,self.font,self.sources)

    def legacy(self, version):
        folder = store.location(version)
        folder.mkdir(parents=True)
        hashes = {}
        for k,name in store.NAMES.items():
            (folder/name).write_bytes(self.sources[k].read_bytes())
            hashes[k] = fingerprint(self.sources[k])
        store.save(folder/"manifest.json", dict(build=version["build"],version=version["version"],sha256=hashes))
        return folder

    def test_migrate_and_prune(self):
        self.assertEqual(store.backup_bytes(), 0)
        current = self.legacy(self.version)
        old = self.legacy(dict(self.version, build="41"))
        other = dict(self.version,version="1.1")
        store.originals(other,self.font,self.sources)
        self.assertEqual(store.originals(self.version,self.font)["ui"].read_bytes(),b"ui")
        self.assertIn("清理 2 套",store.cleanup(self.version,self.font,lambda:None))
        self.assertFalse(old.exists())
        self.assertFalse(store.location(other).exists())
        self.assertEqual(store.backup_bytes(),sum(p.stat().st_size for p in current.iterdir()))
        self.assertTrue((current/(store.NAMES["font"]+".gz")).exists())
        output = self.root/"output"
        output.mkdir()
        restored = store.originals(self.version,self.font,output=output)
        self.assertEqual(restored["font"].read_bytes(),b"font")
        self.assertIn("清理 0 套",store.cleanup(self.version,self.font,lambda:None))

    def test_fail_closed(self):
        old = self.legacy(dict(self.version, build="41"))
        with self.assertRaises(ValueError):
            store.cleanup(self.version,self.font,lambda:None)
        current = self.legacy(self.version)
        def stop():
            raise RuntimeError("游戏状态变化")
        with self.assertRaises(RuntimeError):
            store.cleanup(self.version,self.font,stop)
        self.assertTrue((current/store.NAMES["ui"]).exists())
        (current/store.NAMES["ui"]).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            store.cleanup(self.version,self.font,lambda:None)
        self.assertTrue(old.exists())

    def test_preserve_unknown_and_prune_hotfix(self):
        store.originals(self.version,self.font,self.sources)
        extra = self.legacy(dict(self.version, build="41"))
        (extra/"extra").write_bytes(b"keep")
        damaged = self.legacy(dict(self.version, build="40"))
        (damaged/store.NAMES["card"]).write_bytes(b"bad")
        link = store.BACKUPS/"39"
        link.symlink_to(extra.parent.parent)
        self.sources["ui"].write_bytes(b"new")
        hotfix = dict(self.version,files=dict(self.version["files"],ui=dict(sha256=fingerprint(self.sources["ui"]))))
        store.originals(hotfix,self.font,self.sources)
        self.assertIn("跳过 2 套",store.cleanup(hotfix,self.font,lambda:None))
        self.assertFalse(store.location(self.version).exists())
        self.assertTrue(store.location(hotfix).exists())
        self.assertTrue(link.is_symlink())
        self.assertTrue(damaged.exists())
        self.assertTrue((extra/"extra").exists())

    def test_cleanup_after_install_and_pending_guard(self):
        old = self.legacy(dict(self.version, build="41"))
        store.originals(self.version,self.font,self.sources)
        tx = Mock(targets=self.sources)
        expected = maintenance.pair_hash(tx.targets)
        with patch.multiple(maintenance,BUILD="42",VERSION="1.2",SHASH=self.font), \
             patch.object(maintenance,"pending",return_value=[]) as pending, \
             patch.object(maintenance,"font_pending",return_value=False):
            pending.return_value = ["pending"]
            self.assertIn("清理未完成",maintenance.installed_message(tx,self.version,expected))
            self.assertTrue(old.exists())
            pending.return_value = []
            self.assertIn("清理 1 套",maintenance.installed_message(tx,self.version,expected))
            self.assertFalse(old.exists())

    def test_restore_three_files_from_archive(self):
        fixture = test_install.InstallTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        tx = fixture.tx
        font = fixture.game/"MTGA.app/Contents/font"
        font.write_bytes(b"original")
        resources = font.parent/"resources.assets"
        resources.write_bytes(b"resources")
        self.enterContext(patch("scripts.font_uniform.RESOURCE_HASH",fingerprint(resources)))
        tx.targets["font"] = font
        tx.sources["font"] = self.sources["font"]
        tx.before["font"] = fingerprint(font)
        tx.output = dict(tx.output,font=self.font)
        version = maintenance.identity(tx.steam,tx.files)
        store.originals(version,tx.before["font"],tx.targets)
        tx.apply()
        fixture.clean(tx.output)
        restore = fixture.fresh()
        restore.targets["font"] = font
        restore.before,restore.output = tx.output,tx.before
        output = self.root/"restored"
        output.mkdir()
        restore.sources = store.originals(version,tx.before["font"],output=output)
        restore.apply()
        fixture.clean(tx.before)

    def test_interrupted_three_file_commit(self):
        fixture = test_install.InstallTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        tx = fixture.tx
        font = fixture.game/"MTGA.app/Contents/font"
        font.write_bytes(b"old")
        resources = font.parent/"resources.assets"
        resources.write_bytes(b"resources")
        self.enterContext(patch("scripts.font_uniform.RESOURCE_HASH",fingerprint(resources)))
        tx.targets["font"] = font
        tx.sources["font"] = self.sources["font"]
        tx.before["font"] = fingerprint(font)
        tx.output = dict(tx.output,font=self.font)
        swap = tx.swap
        def crash(key,*args):
            swap(key,*args)
            if key == "font":
                raise SystemExit
        with patch.object(tx,"swap",side_effect=crash), self.assertRaises(SystemExit):
            tx.apply()
        self.assertEqual(tx.current(),tx.output)
        restart = fixture.fresh()
        restart.targets["font"] = font
        restart.before, restart.output = tx.before, tx.output
        self.assertEqual(restart.recover(),"rolled-back")
        fixture.clean(tx.before)
