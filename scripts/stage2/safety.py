"""只读的真实环境检查。模拟库继续使用独立的目录锁和合成状态。"""
from contextlib import contextmanager
import fcntl
import json
import os
import plistlib
import re
import stat
import subprocess

from .inputs import BUNDLED, CODE, ROOT, require
from .storage import directory, regular

HELPER = CODE.parent / "MacOS/mtga-activity" if BUNDLED else CODE / ".build/release/mtga-activity"
APP_ID = "2141910"


@contextmanager
def maintenance_lock(folder=ROOT.parent):
    """与 Swift 启动器使用同一路径和 BSD flock，持有到整个检查结束。"""
    path = directory(folder) / "launcher.lock"
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_nlink == 1 and info.st_mode & 0o077 == 0, "维护锁文件属性异常")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("启动器、游戏会话或其他维护任务已持锁") from exc

        def verify_lock():
            require(os.path.samestat(info, regular(path)), "维护锁文件已被替换")

        verify_lock()
        yield verify_lock
        verify_lock()
    finally:
        os.close(fd)


def require_stopped():
    require(HELPER.is_file(), "缺少进程探针，请先执行 swift build -c release")
    result = subprocess.run([HELPER], capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError(f"进程查询失败（{result.returncode}）：{result.stderr.strip()[:256]}")
    sample = json.loads(result.stdout)
    require(type(sample) is dict and type(sample.get("bundle")) is bool
            and type(sample.get("executable")) is bool, "进程探针返回无效")
    require(not sample["bundle"] and not sample["executable"], "MTGA 应用或同名进程正在运行")


# 只接受本机 AppState 使用的引号字符串和分组。嵌套项不能覆盖顶层状态。
TOKEN = re.compile(r'\s+|\{|\}|"(?:\\.|[^"\\])*"')


def app_fields(text):
    tokens = []
    pos = 0
    for match in TOKEN.finditer(text):
        require(match.start() == pos, "Steam 清单包含未知语法")
        pos = match.end()
        if not match[0].isspace():
            tokens.append(match[0])
    require(pos == len(text) and tokens[:2] == ['"AppState"', '{'], "Steam 清单结构异常")

    def group(i, depth):
        require(depth <= 16, "Steam 清单嵌套层数异常")
        fields = {}
        while i < len(tokens) and tokens[i] != "}":
            require(tokens[i].startswith('"') and i+1 < len(tokens), "Steam 清单缺少键值")
            name = tokens[i][1:-1].lower()
            require(name not in fields, "Steam 清单存在重复键")
            value = tokens[i+1]
            i += 2
            if value == "{":
                fields[name], i = group(i, depth+1)
            else:
                require(value.startswith('"'), "Steam 清单值无效")
                fields[name] = value[1:-1]
        require(i < len(tokens), "Steam 清单未闭合")
        return fields, i+1

    fields, end = group(2, 0)
    require(end == len(tokens), "Steam 清单尾部异常")
    return fields


def steam_status(game):
    require(game.parent.name == "common" and game.parents[1].name == "steamapps",
            "仅支持 Steam 库内的游戏安装目录")
    apps = directory(game.parents[1])
    acf = apps / f"appmanifest_{APP_ID}.acf"
    require(regular(acf).st_size <= 1024**2, "Steam 清单过大")
    fields = app_fields(acf.read_text(encoding="utf-8-sig"))
    require(fields.get("appid") == APP_ID and fields.get("installdir") == game.name,
            "Steam AppID 或安装目录不匹配")

    def number(key):
        value = fields.get(key.lower())
        require(isinstance(value, str) and re.fullmatch("[0-9]{1,20}", value),
                f"Steam 缺少有效的 {key}")
        return int(value)

    flags, build, target = number("StateFlags"), number("buildid"), number("TargetBuildID")
    require(flags == 4, f"Steam 非静止安装状态，StateFlags={flags}")
    require(build > 0 and build == target, "Steam 构建号与目标版本不符")
    result = number("UpdateResult")
    staging_size = number("StagingSize")
    scheduled = number("ScheduledAutoUpdate")
    require(result == 0 and staging_size == 0 and scheduled == 0,
            "Steam 报告更新异常、暂存或待调度更新")
    download, staging = number("BytesToDownload"), number("BytesToStage")
    require(number("BytesDownloaded") == download, "Steam 下载计数未完成")
    require(number("BytesStaged") == staging, "Steam 暂存计数未完成")
    for name in ("downloading", "temp"):
        folder = apps / name
        if any(p.name == name for p in apps.iterdir()):
            directory(folder)
            require(not any(p.name == APP_ID or p.name.startswith(APP_ID + ".")
                            for p in folder.iterdir()), f"Steam {name} 存在本游戏更新残留")
    require(not any(p.name.startswith(acf.name + ".") for p in apps.iterdir()),
            "Steam 安装清单存在临时副本")
    plist = game / "MTGA.app/Contents/Info.plist"
    binary = game / "MTGA.app/Contents/MacOS/MTGA"
    regular(plist)
    regular(binary)
    info = plistlib.loads(plist.read_bytes())
    require(info["CFBundleIdentifier"] == "com.wizards.mtga"
            and info["CFBundleExecutable"] == "MTGA" and os.access(binary, os.X_OK),
            "MTGA.app 标识或主程序异常")
    version = info["CFBundleShortVersionString"]
    require(isinstance(version, str) and re.fullmatch(r"\d+(?:\.\d+)+", version), "游戏版本号异常")
    return {"version": version, "build": str(build), "target": str(target), "flags": flags,
            "downloaded": download, "staged": staging, "update_result": result,
            "staging_size": staging_size, "scheduled": scheduled}


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def snapshot(game):
    """对整个下载树取元数据快照，任何不可读、链接、临时文件或 SQLite 旁文件都阻止通过。"""
    downloads = directory(game / "MTGA_Data/Downloads")
    directory(downloads / "Raw")
    fixed = [game.parents[1] / f"appmanifest_{APP_ID}.acf", game / "MTGA.app/Contents/Info.plist",
             game / "MTGA.app/Contents/MacOS/MTGA"]
    entries = {str(path): stamp(regular(path)) for path in fixed}
    entries[str(downloads)] = stamp(downloads.stat())
    pending = [downloads]
    while pending:
        with os.scandir(pending.pop()) as listing:
            for entry in listing:
                name = entry.name.lower()
                require(not name.endswith((".tmp", ".part", ".partial", ".download", ".downloading",
                                           ".crdownload", "-wal", "-shm", "-journal")),
                        "发现下载临时文件或 SQLite 旁文件")
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    pending.append(entry.path)
                else:
                    require(stat.S_ISREG(info.st_mode), "下载树含链接或特殊文件")
                entries[entry.path] = stamp(info)
    return entries
