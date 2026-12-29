"""模拟库全流程，包含子进程硬退出及二次恢复失败。不会扫描真实 Steam 目录。"""
from contextlib import closing
import base64
import errno
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts.stage2.inputs import LAYERS
from scripts.stage2.inventory import inventory, original_pair, paths
from scripts.stage2.simulation import populate, status
from scripts.stage2.storage import checksum, exclusive, fingerprint, load, new_lab
from scripts.stage2.transaction import Transaction


def edit(path, sql, args=()):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(sql, args)


def fault(*events):
    def inject(event):
        if event in events:
            raise OSError("故障注入 " + event)
    return inject


INTERRUPT = """
import os, sys
from scripts.stage2.transaction import Transaction
def crash(event):
    if event == sys.argv[2]:
        os._exit(91)
op = Transaction(sys.argv[1], crash)
if sys.argv[3] == 'install':
    op.install(sys.argv[4])
else:
    getattr(op, sys.argv[3])()
"""


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.lab = new_lab()
        self.addCleanup(shutil.rmtree, self.lab)
        self.version = {"version": "1.2", "build": "42"}
        self.inputs = {}
        for k, prefix in LAYERS.items():
            path = self.lab / (prefix + "_" + "a"*32 + ".mtga")
            if k == "card":
                for lang in ("enUS", "jaJP"):
                    edit(path, f"CREATE TABLE Localizations_{lang} (LocId INT, Formatted INT, Loc TEXT,"
                         "PRIMARY KEY (LocId, Formatted))")
                    edit(path, f"INSERT INTO Localizations_{lang} VALUES(7,1,?)", (lang,))
                edit(path, "CREATE TABLE Cards (FlavorTextId INT)")
                edit(path, "INSERT INTO Cards VALUES(0)")
            else:
                edit(path, "CREATE TABLE Loc (Key TEXT PRIMARY KEY, Bundle TEXT, enUS TEXT, jaJP TEXT)")
                edit(path, "INSERT INTO Loc VALUES('key','x','hello','テスト')")
            self.inputs[k] = (path, fingerprint(path))
        populate(self.lab, self.version, self.inputs)
        self.generation = inventory(self.lab)
        self.targets = paths(self.generation)
        self.baseline = self.lab / "originals" / checksum(self.generation)
        self.initial = original_pair(self.generation)
        self.run, self.after = self.translation("第一版")
        self.op = Transaction(self.lab)

    def translation(self, text):
        run = self.lab / ("run-" + text)
        run.mkdir()
        info = {**self.version, "originals_unchanged": True, "archive_sha256": "b"*64}
        rows, hashes = [], {}
        for k, (path, sha) in self.inputs.items():
            out = run / path.name
            shutil.copyfile(path, out)
            sql = "UPDATE Localizations_jaJP SET Loc=?" if k == "card" else "UPDATE Loc SET jaJP=?"
            edit(out, sql, (text,))
            hashes[k] = fingerprint(out)
            info[k] = {"filename": path.name, "input_sha256": sha,
                       "output_sha256": hashes[k], "integrity_check": "ok"}
            rows.append({"layer": k, "reason": "changed", "key": [7,1] if k == "card" else ["key"],
                         "after": text})
        (run / "summary.json").write_text(json.dumps(info))
        (run / "rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        return run, hashes

    def assertPair(self, expected):
        self.assertEqual({k: fingerprint(p) for k, p in self.targets.items()}, expected)

    def crash(self, event, action="install"):
        result = subprocess.run([sys.executable, "-c", INTERRUPT, self.lab, event, action, self.run],
                                timeout=15)
        self.assertEqual(result.returncode, 91)

    def test_update_rollback_original_and_idempotence(self):
        self.assertEqual(self.op.install(self.run), "committed")
        self.assertPair(self.after)
        self.assertEqual(self.op.install(self.run), "unchanged")
        saved = {p.name: (p.stat().st_ino, fingerprint(p)) for p in self.baseline.iterdir()}
        self.assertEqual(load(self.baseline/"metadata.json")["version"], self.generation)
        second, updated = self.translation("第二版")
        self.op.install(second)
        self.assertPair(updated)
        self.op.rollback()
        self.assertPair(self.after)
        self.op.install(second)
        self.op.restore()
        self.assertPair(self.initial)
        self.assertEqual(self.op.restore(), "unchanged")
        self.assertEqual(saved, {p.name: (p.stat().st_ino, fingerprint(p))
                                 for p in self.baseline.iterdir()})

    def test_partial_update_reverts_to_previous_translation(self):
        self.op.install(self.run)
        second, _ = self.translation("更新")
        with self.assertRaisesRegex(OSError, "故障注入"):
            Transaction(self.lab, fault("installing:renamed:card")).install(second)
        self.assertPair(self.after)
        self.assertEqual(status(self.lab)["phase"], "reverted")
        self.op.restore()
        self.assertPair(self.initial)

    def test_crash_boundaries(self):
        for event in ("prepared", "installing:renamed:card", "installing:recorded:card",
                      "installing:renamed:ui", "before-commit"):
            with self.subTest(event=event):
                self.crash(event)
                self.assertIsNotNone(status(self.lab)["pending"])
                with self.assertRaisesRegex(ValueError, "未完成"):
                    self.op.install(self.run)
                self.assertEqual(Transaction(self.lab).recover(), "reverted")
                self.assertPair(self.initial)
                self.assertEqual(self.op.recover(), "idle")
        self.crash("committed")
        self.assertEqual(self.op.recover(), "idle")
        self.assertPair(self.after)

    def test_crash_during_restore_and_again_during_recovery(self):
        self.op.install(self.run)
        self.crash("before-commit", "restore")
        self.assertPair(self.initial)
        self.crash("reverting:renamed:ui", "recover")
        self.assertPair({"card": self.initial["card"], "ui": self.after["ui"]})
        self.op.recover()
        self.assertPair(self.after)

    def test_recovery_failure_preserves_both_errors_and_before(self):
        op = Transaction(self.lab, fault("before-commit", "reverting:before:card"))
        with self.assertRaises(ExceptionGroup) as raised:
            op.install(self.run)
        self.assertEqual(len(raised.exception.exceptions), 2)
        log = load(next(self.lab.glob("error-*.json")))
        self.assertIn("before-commit", log["errors"][0])
        self.assertIn("reverting:before:card", log["errors"][1])
        folder = self.lab / ("tx-" + status(self.lab)["pending"])
        for k in LAYERS:
            self.assertEqual(fingerprint(folder / ("before-" + k)), self.initial[k])
            self.assertEqual(fingerprint(self.baseline/k), self.initial[k])
        self.op.recover()
        self.assertPair(self.initial)

    def test_unknown_file_and_corrupt_snapshot_stop_recovery_before_any_write(self):
        self.crash("before-commit")
        target = self.targets["card"]
        target.write_bytes(b"external change")
        with self.assertRaisesRegex(ValueError, "未知状态"):
            self.op.recover()
        self.assertEqual(target.read_bytes(), b"external change")
        self.assertEqual(fingerprint(self.targets["ui"]), self.after["ui"])
        shutil.copyfile(self.run/target.name, target)
        before = self.lab / ("tx-" + status(self.lab)["pending"]) / "before-card"
        before.chmod(0o600)
        before.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "回退副本损坏"):
            self.op.recover()
        self.assertPair(self.after)
        self.assertTrue(before.exists())
        self.assertIsNotNone(status(self.lab)["pending"])

    def test_no_adoption_of_pretranslated_or_mixed_files(self):
        for k in LAYERS:
            path = self.targets[k]
            shutil.copyfile(self.run/path.name, path)
            with self.assertRaisesRegex(ValueError, "拒绝接管"):
                self.op.install(self.run)
            self.assertFalse(self.baseline.exists())

    def test_known_translation_cannot_be_relabelled_by_new_manifest(self):
        self.op.install(self.run)
        manifest = self.targets["card"].parents[1] / "Manifest_simulation.mtga"
        data = json.loads(manifest.read_bytes())
        other, _ = self.translation("第二版")
        summary = json.loads((other/"summary.json").read_bytes())
        for asset in data["Assets"]:
            k = next(k for k, p in self.targets.items() if p.name == asset["Name"])
            asset["sha256"] = base64.b64encode(bytes.fromhex(self.after[k])).decode()
            asset["Length"] = self.targets[k].stat().st_size
            summary[k]["input_sha256"] = self.after[k]
        manifest.write_text(json.dumps(data))
        (other/"summary.json").write_text(json.dumps(summary))
        with self.assertRaisesRegex(ValueError, "已知汉化"):
            self.op.install(other)
        self.assertPair(self.after)
        self.assertEqual(list((self.lab/"originals").iterdir()), [self.baseline])

    def test_version_change_blocks_recovery_until_original_context_returns(self):
        self.crash("installing:renamed:card")
        acf = self.lab / "steamapps/appmanifest_2141910.acf"
        old = acf.read_text()
        acf.write_text(old.replace('"42"', '"43"'))
        with self.assertRaisesRegex(ValueError, "身份不一致"):
            self.op.recover()
        self.assertPair({"card": self.after["card"], "ui": self.initial["ui"]})
        acf.write_text(old)
        self.assertEqual(self.op.recover(), "reverted")
        self.assertPair(self.initial)

    def test_second_rename_out_of_space(self):
        replace = os.replace
        def fail_ui(src, dst):
            if dst == self.targets["ui"]:
                raise OSError(errno.ENOSPC, "模拟磁盘写满")
            replace(src, dst)
        with patch("os.replace", side_effect=fail_ui), self.assertRaises(OSError) as error:
            self.op.install(self.run)
        self.assertEqual(error.exception.errno, errno.ENOSPC)
        self.assertPair(self.initial)
        self.assertIsNone(status(self.lab)["pending"])

    def test_wrong_build_and_independent_initial_backups(self):
        self.op.install(self.run)
        acf = self.lab / "steamapps/appmanifest_2141910.acf"
        first = acf.read_text()
        acf.write_text(first.replace('"42"', '"43"'))
        for operation in (self.op.restore, self.op.rollback):
            with self.assertRaisesRegex(ValueError, "拒绝接管"):
                operation()
        self.assertPair(self.after)
        acf.write_text(first)
        self.op.restore()
        acf.write_text(first.replace('"42"', '"43"'))
        with self.assertRaisesRegex(ValueError, "版本不匹配"):
            self.op.install(self.run)
        self.version["build"] = "43"
        newer, _ = self.translation("新版本")
        self.op.install(newer)
        self.assertEqual(len(list((self.lab / "originals").iterdir())), 2)
        self.assertTrue(self.baseline.exists())

    def test_corrupt_baseline_is_retained(self):
        self.op.install(self.run)
        damaged = self.baseline/"ui"
        damaged.chmod(0o600)
        damaged.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "纯净备份损坏"):
            self.op.restore()
        self.assertPair(self.after)
        self.assertEqual(damaged.read_bytes(), b"corrupt")

    def test_corrupt_or_unexpected_candidate(self):
        target = self.run/self.targets["card"].name
        edit(target, "UPDATE Cards SET FlavorTextId=1")
        with self.assertRaisesRegex(ValueError, "候选库摘要"):
            self.op.install(self.run)
        report = self.run/"summary.json"
        info = json.loads(report.read_text())
        info["card"]["output_sha256"] = fingerprint(target)
        report.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "计划外"):
            self.op.install(self.run)
        self.assertPair(self.initial)

    def test_game_starts_between_writes(self):
        flag = self.lab / "running"
        def start_game(event):
            if event == "installing:before:ui":
                flag.touch()
        with self.assertRaises(ExceptionGroup):
            Transaction(self.lab, start_game).install(self.run)
        self.assertPair({"card": self.after["card"], "ui": self.initial["ui"]})
        with self.assertRaisesRegex(ValueError, "正在运行"):
            self.op.recover()
        flag.unlink()
        self.op.recover()
        self.assertPair(self.initial)

    def test_lock_space_download_and_sqlite_sidecars(self):
        with exclusive(self.lab), self.assertRaisesRegex(RuntimeError, "维护任务"):
            self.op.install(self.run)
        with patch("scripts.stage2.inventory.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaisesRegex(ValueError, "空间不足"):
                self.op.install(self.run)
        for extra in (Path(str(self.targets["ui"]) + "-wal"), self.targets["card"].parent/"x.part"):
            extra.touch()
            with self.assertRaises(ValueError):
                self.op.install(self.run)
            extra.unlink()
        self.assertPair(self.initial)
        self.assertFalse(self.baseline.exists())

    def test_damaged_state_and_link_rejected(self):
        self.op.install(self.run)
        state = self.lab/"state.json"
        state.write_text(state.read_text().replace("committed", "damaged"))
        with self.assertRaisesRegex(ValueError, "校验失败"):
            self.op.restore()
        self.assertPair(self.after)
        path = self.targets["ui"]
        path.unlink()
        path.symlink_to(self.inputs["ui"][0])
        with self.assertRaisesRegex(ValueError, "链接"):
            inventory(self.lab)
        with self.assertRaisesRegex(ValueError, "仅允许"):
            Transaction(self.lab.parent).restore()
