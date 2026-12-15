#!/usr/bin/env bash
# Downloads the pinned AsaApi headers/import library and fmt into plugin/deps.
set -euo pipefail
ASAAPI_VERSION="${ASAAPI_VERSION:-2.11}"
ASAAPI_COMMIT="${ASAAPI_COMMIT:-bd376a0422291b0b1bf15a0b7868e7e275605da9}"
FMT_COMMIT="${FMT_COMMIT:-b4ffa39b9994c961418406f47358791d89a5aa48}"
cd "$(dirname "$0")"; mkdir -p deps; cd deps
fetch() { # repo commit dir
  [ -d "$3/.git" ] && return
  git init -q "$3"; git -C "$3" remote add origin "https://github.com/$1"
  git -C "$3" fetch -q --depth 1 origin "$2"; git -C "$3" checkout -q FETCH_HEAD
}
fetch ArkServerApi/AsaApi "$ASAAPI_COMMIT" AsaApi
fetch fmtlib/fmt "$FMT_COMMIT" fmt
if [ ! -f AsaApi.lib ]; then
  curl -fsSL -o asaapi.zip "https://github.com/ArkServerApi/AsaApi/releases/download/${ASAAPI_VERSION}/AsaApi_${ASAAPI_VERSION}.zip"
  unzip -qo -j asaapi.zip 'Lib/AsaApi.lib' -d . && rm asaapi.zip
fi
echo "deps ready in $(pwd)"
