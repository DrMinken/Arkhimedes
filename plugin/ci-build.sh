#!/usr/bin/env bash
# Builds LivePositions.dll on Linux with the real MSVC compiler running under Wine
# (https://github.com/mstorsjo/msvc-wine) - the same compiler AsaApi itself is built with.
# Needs: wine64, python3, msitools, cmake, ninja-build, git, curl, unzip.
# By running this you accept the Visual Studio Build Tools license (it downloads MSVC from Microsoft).
# MSVC_DIR (default plugin/deps/msvc, ~2 GB) is reused between runs - cache it in CI.
# Output: plugin/dist/LivePositions/
set -euo pipefail
MSVC_WINE_COMMIT="${MSVC_WINE_COMMIT:-5dd115047b7ddcbb53cbc8b5b14163a20f4334fe}"
cd "$(dirname "$0")"
./fetch-deps.sh
MSVC_DIR="${MSVC_DIR:-$PWD/deps/msvc}"
if [ ! -x "$MSVC_DIR/bin/x64/cl" ]; then
  if [ ! -d deps/msvc-wine/.git ]; then
    git init -q deps/msvc-wine; git -C deps/msvc-wine remote add origin https://github.com/mstorsjo/msvc-wine
    git -C deps/msvc-wine fetch -q --depth 1 origin "$MSVC_WINE_COMMIT"; git -C deps/msvc-wine checkout -q FETCH_HEAD
  fi
  PYTHONUNBUFFERED=1 deps/msvc-wine/vsdownload.py --accept-license --dest "$MSVC_DIR" --architecture x64 \
    --with-asan no --with-atl no --with-dia no --with-msbuild no
  deps/msvc-wine/install.sh "$MSVC_DIR"
fi
export WINEDEBUG=-all MSVC_PATH="$MSVC_DIR/bin/x64"
WINE="$(command -v wine64 || command -v wine)"
"$WINE" wineboot --init >/dev/null 2>&1 || true
wineserver -w 2>/dev/null || true
cmake --fresh -S . -B build-ci -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_TOOLCHAIN_FILE=cmake/msvc-wine.cmake
cmake --build build-ci
rm -rf dist; mkdir -p dist/LivePositions
cp build-ci/LivePositions.dll PluginInfo.json config.json dist/LivePositions/
echo "built: $(pwd)/dist/LivePositions"
