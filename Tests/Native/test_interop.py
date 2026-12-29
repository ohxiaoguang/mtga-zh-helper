"""在可读取 macOS 进程表的环境中测试。只执行临时编译的阻塞小程序。"""
import json
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import unittest

from scripts.stage2.safety import HELPER, maintenance_lock, require_stopped


class InteropTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.launcher = self.root / "launcher"
        shutil.copy(HELPER.with_name("launcher"), self.launcher)
        self.stub = self.root / "MTGA.app/Contents/MacOS/MTGA"
        self.stub.parent.mkdir(parents=True)
        subprocess.run(["xcrun", "clang", "-x", "c", "-", "-o", self.stub], check=True,
                       input=b'#include <unistd.h>\nint main(void){char x;write(1,"!",1);read(0,&x,1);return 0;}')

    def test_lock_both_directions_and_kernel_name(self):
        require_stopped()
        with maintenance_lock(self.root):
            denied = subprocess.run([self.launcher, self.stub], capture_output=True, timeout=5)
            self.assertEqual(denied.returncode, 75)
            self.assertIn(b"busy", denied.stderr)
        with subprocess.Popen([self.launcher, self.stub], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                self.assertEqual(child.stdout.read(1), b"!")
                with self.assertRaisesRegex(RuntimeError, "持锁"), maintenance_lock(self.root):
                    self.fail("维护锁应由模拟进程继承")
                probe = subprocess.run([HELPER], check=True, capture_output=True, timeout=5)
                self.assertIs(json.loads(probe.stdout)["executable"], True)
                with self.assertRaisesRegex(ValueError, "正在运行"):
                    require_stopped()
            finally:
                child.communicate(input=b"x", timeout=5)
        self.assertEqual(child.returncode, 0)
        with maintenance_lock(self.root):
            require_stopped()
