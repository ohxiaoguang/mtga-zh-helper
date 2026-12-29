from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
