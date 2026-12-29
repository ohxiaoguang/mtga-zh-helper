"""使用 SwiftPM 校验过的 Sparkle 工具签署 DMG 和更新清单。"""
import os
from pathlib import Path
import re
import subprocess
import sys
from xml.etree import ElementTree as ET

TOOL = ".build/artifacts/sparkle/Sparkle/bin/sign_update"
APP = "com.github.ohxiaoguang.mtga-zh-helper"
BASE = "https://github.com/ohxiaoguang/mtga-zh-helper/releases/download"
NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"


def feed(version, size, signature):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or size <= 0:
        raise ValueError("版本号或文件大小无效")
    ET.register_namespace("sparkle", NS)
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "mtga-zh-helper"
    ET.SubElement(channel, f"{{{NS}}}bundleIdentifier").text = APP
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = "mtga-zh-helper " + version
    for field, value in [("version", version), ("shortVersionString", version), ("minimumSystemVersion", "13.0")]:
        ET.SubElement(item, f"{{{NS}}}" + field).text = value
    ET.SubElement(item, "enclosure", {
        "url": f"{BASE}/v{version}/mtga-zh-helper-{version}-arm64.dmg",
        "length": str(size), "type": "application/octet-stream", f"{{{NS}}}edSignature": signature})
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def publish(version):
    key = os.environ.pop("SPARKLE_PRIVATE_KEY", "")
    if not key and os.getenv("CI"):
        sys.exit("缺少 Sparkle 发布密钥")
    def sign(*args):
        source = ["--ed-key-file", "-"] if key else ["--account", APP]
        return subprocess.check_output([TOOL, *source, *args], input=key + "\n" if key else None, text=True).strip()

    dmg = Path(f"dist/mtga-zh-helper-{version}-arm64.dmg")
    xml = Path("dist/appcast.xml")
    signature = sign("-p", dmg)
    sign("--verify", dmg, signature)
    xml.write_bytes(feed(version, dmg.stat().st_size, signature))
    sign(xml)
    sign("--verify", xml)
    # 独立使用应用内置公钥验签，防止 CI 密钥配错。
    subprocess.run(["swift", "scripts/verify-update.swift", str(dmg), signature], check=True)


if __name__ == "__main__":
    publish(sys.argv[1])
