#!/bin/sh
# 仅把构建产物放在项目内，保持 Steam 测试路径不随 SwiftPM 清理而变化。
set -eu
cd "$(dirname "$0")/.."
swift build -c release --product launcher
mkdir -p .local
install -m 755 .build/release/launcher .local/launcher
printf '"%s/.local/launcher" %%command%%\n' "$PWD"
