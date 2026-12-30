#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
out=${1:-.local}
version=${2:-0.5.0}
app="$out/mtga-zh-helper.app/Contents"
mkdir -p "$app/MacOS"
install -m 755 .build/release/Manager "$app/MacOS/mtga-zh-helper"
cat > "$app/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.github.ohxiaoguang.mtga-zh-helper</string>
<key>CFBundleExecutable</key><string>mtga-zh-helper</string>
<key>CFBundleName</key><string>mtga-zh-helper</string>
<key>CFBundleIconFile</key><string>AppIcon.icns</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$version</string>
<key>CFBundleVersion</key><string>$version</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
mkdir -p "$app/Frameworks" "$app/Resources"
icons=$(mktemp -d)
trap 'rm -rf "$icons"' EXIT
mkdir "$icons/AppIcon.iconset"
swift scripts/app-icon.swift "$icons/AppIcon.iconset"
iconutil -c icns "$icons/AppIcon.iconset" -o "$app/Resources/AppIcon.icns"
ditto .build/artifacts/sparkle/Sparkle/Sparkle.xcframework/macos-arm64_x86_64/Sparkle.framework "$app/Frameworks/Sparkle.framework"
install -m 644 .build/checkouts/Sparkle/LICENSE "$app/Resources/Sparkle-LICENSE.txt"
install -m 644 LICENSE "$app/Resources/LICENSE.txt"
plutil -lint "$app/Info.plist"
if [ "$out" != .local ]; then
    plist="$app/Info.plist"
    plutil -insert SUFeedURL -string 'https://github.com/ohxiaoguang/mtga-zh-helper/releases/latest/download/appcast.xml' "$plist"
    plutil -insert SUPublicEDKey -string "$(cat config/sparkle.pub)" "$plist"
    plutil -insert SURequireSignedFeed -bool YES "$plist"
    plutil -insert SUVerifyUpdateBeforeExtraction -bool YES "$plist"
    plutil -insert SURequireFeedBundleIdentifier -bool YES "$plist"
    plutil -insert SUEnableAutomaticChecks -bool YES "$plist"
    plutil -insert SUAllowsAutomaticUpdates -bool NO "$plist"
    for name in Companion launcher mtga-activity; do
        install -m 755 ".build/release/$name" "$app/MacOS/$name"
        codesign --force --sign - "$app/MacOS/$name"
    done
    scripts/embed-runtime.sh "$app/Resources"
    mkdir -p "$app/Resources/scripts/stage2"
    for file in $(git ls-files 'scripts/*.py'); do
        [ "$file" != scripts/appcast.py ] || continue
        install -m 644 "$file" "$app/Resources/$file"
    done
    codesign --force --sign - "$out/mtga-zh-helper.app"
    codesign --verify --deep --strict "$out/mtga-zh-helper.app"
    exit 0
fi
# 保留 Steam 参数中的原路径，同目录原子发布，原来已执行的进程不受影响。
for name in Companion launcher; do
    install -m 755 ".build/release/$name" ".local/.$name.new"
    mv -f ".local/.$name.new" ".local/$name"
done
