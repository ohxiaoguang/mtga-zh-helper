"""下载和输入门禁。只允许本地分析，不提供游戏写入接口。"""
import base64
import hashlib
import json
import plistlib
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

CODE = Path(__file__).resolve().parents[2]
BUNDLED = CODE.parts[-2:] == ("Contents", "Resources")
LOCAL = CODE / ".local"
if BUNDLED:
    previous = Path.home() / "Code/mtga-zh-helper/.local"
    LOCAL = previous if (previous/"launcher.lock").exists() else Path.home() / "Library/Application Support/mtga-zh-helper"
ROOT = LOCAL / "stage2"
SOURCE = "https://package.lenitatis.com/version.json"
LAYERS = {"card": "Raw_CardDatabase", "ui": "Raw_ClientLocalization"}
LIMIT = 512 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def metadata(path):
    data = json.loads(path.read_bytes())
    sha = data["sha256"].lower()
    url = urlsplit(data["url"])
    require(re.fullmatch("[0-9a-f]{64}", sha), "版本摘要无效")
    require(url.scheme == "https" and re.fullmatch(r"[a-z0-9-]+\.tcb\.qcloud\.la", url.netloc)
            and url.path.lower() == f"/mtgatrans/packages/{sha}.zip"
            and not url.query and not url.fragment, "需人工核实新的下载地址")
    return sha, data["url"]


def fetch():
    # 不加载用户 curl 配置，不跟随重定向。临时文件校验后才替换缓存。
    def get(url, path, limit):
        subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "--fail", "--silent",
                        "--show-error", "--connect-timeout", "10", "--max-time", "180",
                        "--max-filesize", str(limit), "--output", str(path), url], check=True)
        require(0 < path.stat().st_size <= limit, "下载长度异常")

    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        version = Path(folder) / "version.json"
        package = Path(folder) / "package.zip"
        get(SOURCE, version, 65536)
        sha, url = metadata(version)
        get(url, package, LIMIT)
        require(digest(package) == sha, "汉化包 SHA-256 不匹配")
        package.replace(ROOT / package.name)
        version.replace(ROOT / version.name)


def extract(package, expected, folder):
    """只复制精确匹配的普通文件到固定文件名，不使用 ZIP 路径创建目录。"""
    require(not package.is_symlink() and package.stat().st_size <= LIMIT, "包路径或长度异常")
    result = {}
    with package.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "包摘要不符")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            require(len(entries) <= 2048, "ZIP 条目过多")
            seen = set()
            for entry in entries:
                name = entry.orig_filename
                parts = name.removesuffix("/").split("/")
                kind = stat.S_IFMT(entry.external_attr >> 16)
                require(name == entry.filename and not (entry.flag_bits & 1)
                        and not any(x in ("", ".", "..") for x in parts)
                        and ":" not in name and "\\" not in name
                        and kind in (0, stat.S_IFREG, stat.S_IFDIR)
                        and name.casefold() not in seen, "ZIP 含重复或不安全条目")
                seen.add(name.casefold())
            for layer, prefix in LAYERS.items():
                info = archive.getinfo(f"BepInEx/extras/{prefix}.mtga")
                require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                        and not (info.external_attr & 0x10)
                        and 100 <= info.file_size <= LIMIT, "目标条目类型或大小无效")
                path = folder / (prefix + ".mtga")
                with archive.open(info) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 1024**2)
                require(path.stat().st_size == info.file_size, "提取长度异常")
                result[layer] = path
    return result


def identity(game):
    with (game / "MTGA.app/Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    steam = (game.parents[1] / "appmanifest_2141910.acf").read_text()
    fields = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', steam))
    require(info["CFBundleIdentifier"] == "com.wizards.mtga"
            and fields["appid"] == "2141910" and fields["installdir"] == game.name
            and fields["StateFlags"] == "4"
            and fields.get("TargetBuildID", fields["buildid"]) == fields["buildid"],
            "Steam 游戏身份或更新状态异常")
    return {"version": info["CFBundleShortVersionString"], "build": fields["buildid"]}


def originals(game):
    downloads = game / "MTGA_Data/Downloads"
    raw = downloads / "Raw"
    assets = []
    for manifest in downloads.glob("Manifest_*.mtga"):
        assets.extend(json.loads(manifest.read_bytes())["Assets"])
    result = {}
    for layer, prefix in LAYERS.items():
        rows = [x for x in assets if x["Name"].startswith(prefix + "_")]
        paths = list(raw.glob(prefix + "_*.mtga"))
        require(len(rows) == len(paths) == 1, f"{prefix} 资源或清单不唯一")
        path, row = paths[0], rows[0]
        before = path.stat()
        require(not path.is_symlink() and path.is_file() and row["Name"] == path.name
                and not any(raw.glob(path.name + "-*")) and before.st_size == row["Length"],
                f"{prefix} 清单、路径、旁文件或长度异常")
        sha = digest(path)
        after = path.stat()
        require(sha == base64.b64decode(row["sha256"], validate=True).hex()
                and (before.st_ino, before.st_mtime_ns) == (after.st_ino, after.st_mtime_ns),
                f"{prefix} 已发生变化或哈希不符")
        result[layer] = (path, sha, after.st_ino, after.st_mtime_ns)
    return result
