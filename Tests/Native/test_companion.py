"""只启动临时的模拟父进程和测试用悬浮窗，使用合成事件。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


def alive(pid):
    try:
        os.kill(pid,0)
        return True
    except ProcessLookupError:
        return False


class CompanionTests(unittest.TestCase):
    def test_parent_exit(self):
        tmp=self.enterContext(tempfile.TemporaryDirectory())
        root=Path(tmp).resolve()
        local=root/".local"
        local.mkdir()
        (root/"scripts").mkdir()
        helper=local/"Companion"
        shutil.copy(".build/release/Companion",helper)
        (root/"scripts/assistant.py").write_text("""
from pathlib import Path
import os,time,json
Path("started").write_text(str(os.getpid()))
print(json.dumps(dict(kind="pack",title="模拟轮抽",rows=[dict(name="测试牌",detail="示例",stats="51%")])),flush=True)
time.sleep(15)
""")
        stub="""import subprocess,sys,os
p=subprocess.Popen([sys.argv[1],str(os.getpid()),"0"],stdout=subprocess.DEVNULL)
print(p.pid,flush=True)
input()
"""
        with subprocess.Popen([sys.executable,"-c",stub,helper],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as parent:
            pid=int(parent.stdout.readline())
            try:
                for _ in range(60):
                    if (root/"started").exists():
                        break
                    time.sleep(.1)
                self.assertTrue((root/"started").exists())
                worker=int((root/"started").read_text())
                time.sleep(.7)
                self.assertTrue(alive(pid) and alive(worker))
            finally:
                parent.communicate(input=b"\n",timeout=3)
        for _ in range(40):
            if not alive(pid) and not alive(worker):
                break
            time.sleep(.1)
        self.assertFalse(alive(pid))
        self.assertFalse(alive(worker))
