#!/bin/bash
set -euo pipefail
resources="$1"
cache="$PWD/.local/runtime-cache"
mkdir -p "$cache/wheels"
archive="$cache/python.tar.gz"
if ! test -f "$archive"; then
    curl -q -fLsS --retry 3 --proto '=https' --proto-redir '=https' \
      'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz' -o "$archive.part"
    mv "$archive.part" "$archive"
fi
echo "d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8  $archive" | shasum -a 256 -c -
tar -xzf "$archive" -C "$resources"
runtime="$resources/python"
py="$runtime/bin/python3.13"
"$py" -I -B -m pip --isolated install --disable-pip-version-check --no-compile --no-deps --only-binary=:all: \
    --find-links "$cache/wheels" --require-hashes -r config/runtime.txt
# 只保留运行所需的入口与库，保留第三方许可文件。
find "$runtime/bin" -mindepth 1 ! -name python3.13 -delete
rm -rf "$runtime/include" "$runtime/share" "$runtime/lib/python3.13/site-packages/pip"
find "$runtime" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$runtime" -type f \( -name '*.so' -o -name '*.dylib' -o -name python3.13 \) -exec codesign --force --sign - {} \;
"$py" -I -B -c 'import UnityPy, sqlite3, sys; assert sys.version_info[:3] == (3,13,18) and UnityPy.__version__ == "1.25.2"'
