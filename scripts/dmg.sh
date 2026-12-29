#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
version=${1:-0.5.0}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && $(uname -m) == arm64 ]]
name=mtga-zh-helper
mkdir -p dist
tmp=$(mktemp -d "$PWD/dist/build.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
swift build -c release
scripts/package.sh "$tmp/image" "$version"
contents="$tmp/image/$name.app/Contents"
swiftc -F "$contents/Frameworks" -Xlinker -rpath -Xlinker "$contents/Frameworks" \
    scripts/verify-updater.swift -o "$tmp/verify-updater"
HOME="$tmp/home" "$tmp/verify-updater" "$tmp/image/$name.app"
for binary in "$contents"/MacOS/*; do
    lipo "$binary" -verify_arch arm64
done
# 从包内加载，确保不依赖构建机的工作目录、游戏或实验记录。
(
    cd "$contents/Resources"
    HOME="$tmp/home" PATH=/usr/bin:/bin ./python/bin/python3.13 -B -E -s - <<'PY'
from pathlib import Path
from scripts import maintenance, assistant, font_dynamic
from scripts.stage2 import safety
assert maintenance.LOCAL == Path.home() / "Library/Application Support/mtga-zh-helper"
assert safety.HELPER.is_file() and safety.HELPER.parent == Path.cwd().parent / "MacOS"
PY
)
ln -s /Applications "$tmp/image/Applications"
file="$name-$version-arm64.dmg"
hdiutil create -volname "$name" -srcfolder "$tmp/image" -format UDZO "$tmp/$file"
hdiutil verify "$tmp/$file"
mv -f "$tmp/$file" "dist/$file"
(cd dist && shasum -a 256 "$file" > "$file.sha256" && shasum -a 256 -c "$file.sha256")
