from unittest.mock import patch
import unittest
from scripts import maintenance as service
import test_install


class Updates(unittest.TestCase):
    def test_prompt_only_when_different_and_known(self):
        for state,local,expected in [("原版","",False), ("已汉化","a",False),
                                     ("已汉化","b",True), ("需要恢复","b",False)]:
            with patch.object(service,"status",return_value=dict(state=state, installed=local)), \
                 patch.object(service,"remote",return_value=("a","url")), \
                 patch.object(service,"steam_status"), patch.object(service,"resource_files"), \
                 patch.object(service,"baseline"):
                self.assertEqual(bool(service.check().get("update")),expected)

    def test_timeout_never_writes(self):
        with patch.object(service,"status",return_value=dict(state="已汉化",installed="a")), \
             patch.object(service,"remote",side_effect=TimeoutError), \
             patch.object(service,"transaction") as write:
            with self.assertRaises(TimeoutError):
                service.check()
            write.assert_not_called()

    def test_rollback_of_restore_keeps_translated_pair(self):
        fixture=test_install.InstallTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        tx=fixture.tx
        original=tx.before
        translated=tx.output
        sources=tx.sources
        tx.apply()
        tx=fixture.fresh()
        tx.before,tx.output=translated,original
        tx.sources={}
        for k,p in sources.items():
            path=p.parent/("original-"+k)
            import sqlite3
            from contextlib import closing
            import shutil
            shutil.copyfile(p,path)
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA user_version=0")
            tx.sources[k]=path
        # 从这一轮的新基线确定模拟替换内容。
        tx.output=service.pair_hash(tx.sources)
        swap=tx.swap
        def stop(*args):
            swap(*args)
            raise SystemExit
        with patch.object(tx,"swap",side_effect=stop), self.assertRaises(SystemExit):
            tx.apply()
        fresh=fixture.fresh()
        fresh.before,fresh.output=translated,tx.output
        self.assertEqual(fresh.recover(),"rolled-back")
        fixture.clean(translated)


class MixedInstallation(unittest.TestCase):
    def test_only_registered_combinations(self):
        raw = {k:service.FIRST[k]["input_sha256"] for k in service.KEYS}
        version = dict(service.FIRST, files={k:{"sha256":h} for k,h in raw.items()})
        for key in service.KEYS:
            mixed = dict(raw, **{key:service.OUTPUT[key]})
            self.assertTrue(service.partial(version, mixed))
            self.assertFalse(service.partial(dict(version,build="other"), mixed))
            self.assertFalse(service.partial(version,dict(mixed, **{key:"unknown"})))
        self.assertFalse(service.partial(version,raw))
        self.assertFalse(service.partial(version,service.OUTPUT))

    def test_restore_only_ui_and_rollback(self):
        import shutil
        fixture = test_install.InstallTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        tx = fixture.tx
        ui = tx.targets["ui"]
        original = tx.sources["ui"].parent/"original"
        shutil.copyfile(ui,original)
        shutil.copyfile(tx.sources["ui"],ui)
        card_inode = tx.targets["card"].stat().st_ino
        tx.output = tx.before.copy()
        tx.before = service.pair_hash(tx.targets)
        tx.sources = {"ui":original}
        swap = tx.swap
        def fail(*args):
            swap(*args)
            if args[1] == "after":
                raise OSError("模拟中断")
        with patch.object(tx,"swap",side_effect=fail), self.assertRaises(OSError):
            tx.apply()
        fixture.clean(tx.before)
        tx.apply()
        fixture.clean(tx.output)
        self.assertEqual(card_inode,tx.targets["card"].stat().st_ino)
