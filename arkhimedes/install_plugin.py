"""Install the optional ARK server plugin without a server manager."""

import argparse
import hashlib
import json
import re
import shutil
import stat
import sys
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import BadZipFile, ZipFile


ASAAPI_REPO = "ArkServerApi/AsaApi"
PLUGIN_REPO = "DrMinken/Arkhimedes"
LOADER = "AsaApiLoader.exe"
API_DLL = "ArkApi/AsaApi.dll"
PLUGIN_DLL = "LivePositions/LivePositions.dll"
PLUGIN_INFO = "LivePositions/PluginInfo.json"
PLUGIN_CONFIG = "LivePositions/config.json"
BUNDLED_PLUGIN = Path(__file__).resolve().parents[1] / "plugin/prebuilt/LivePositions.zip"


def fetch_release(repo, asset_pattern, work):
    with urllib.request.urlopen(f"https://api.github.com/repos/{repo}/releases/latest",
                                timeout=30) as response:
        release = json.load(response)
    tag = release["tag_name"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", tag):
        raise ValueError(f"{repo}: unexpected release tag {tag!r}")
    for asset in release["assets"]:
        name = asset["name"]
        if not re.fullmatch(asset_pattern, name):
            continue
        url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
        print(f"Downloading {repo} {tag}: {name}", flush=True)
        path = work / name
        digest = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as response, path.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
        if asset.get("digest") and asset["digest"] != f"sha256:{digest.hexdigest()}":
            raise ValueError(f"{repo}: checksum mismatch for {name}")
        return path
    raise ValueError(f"{repo} {tag}: no matching release ZIP found")


def stage(archive, directory, required, optional=()):
    with ZipFile(archive) as zf:
        entries = set(zf.namelist())
        missing = set(required) - entries
        if missing:
            raise ValueError(f"{archive.name} is missing: {', '.join(sorted(missing))}")
        for name in (*required, *(name for name in optional if name in entries)):
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as source, path.open("wb") as out:
                shutil.copyfileobj(source, out)


def install_files(source, dest, preserve_existing=False, last=()):
    files = sorted(path.relative_to(source) for path in source.rglob("*") if path.is_file())
    for name in sorted(files, key=lambda path: path.as_posix() in last):
        target = dest / name
        if (preserve_existing or name.as_posix() == PLUGIN_CONFIG) and (
                target.exists() or target.is_symlink()):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as out:
            temp = Path(out.name)
            try:
                with (source / name).open("rb") as src:
                    shutil.copyfileobj(src, out)
                out.close()
                mode = stat.S_IMODE(target.stat().st_mode) if target.is_file() else 0o644
                temp.chmod(mode)
                temp.replace(target)
            finally:
                out.close()
                temp.unlink(missing_ok=True)


def install(root, with_asaapi=False, asaapi_zip=None, plugin_zip=None):
    win64 = root.resolve() / "ShooterGame/Binaries/Win64"
    if not (win64 / "ArkAscendedServer.exe").is_file():
        raise ValueError(f"ARK server executable not found in {win64}. "
                         "Point to the dedicated server folder containing ShooterGame.")

    has_loader = (win64 / LOADER).is_file()
    has_api = (win64 / API_DLL).is_file()
    if has_loader != has_api:
        raise ValueError(f"Incomplete or nonstandard AsaApi install in {win64}. "
                         "Restore a working standard AsaApi install before continuing.")
    if not has_loader and not (with_asaapi or asaapi_zip):
        raise ValueError("AsaApi is not installed. Use --with-asaapi or --asaapi-zip after stopping ARK.")

    with TemporaryDirectory(prefix="arkhimedes-plugin-") as temp:
        work = Path(temp)
        plugin = work / "plugin"
        plugin_files = (PLUGIN_DLL, PLUGIN_INFO, PLUGIN_CONFIG)
        if plugin_zip is not None:
            stage(plugin_zip, plugin, plugin_files)
        else:
            try:
                archive = fetch_release(PLUGIN_REPO, r"LivePositions\.zip", work)
            except (OSError, ValueError, KeyError) as exc:
                if not BUNDLED_PLUGIN.is_file():
                    raise
                print(f"Could not fetch the LivePositions release: {exc}. Using the bundled ZIP.",
                      file=sys.stderr)
                archive = BUNDLED_PLUGIN
            stage(archive, plugin, plugin_files)

        if not has_loader:
            archive = asaapi_zip or fetch_release(ASAAPI_REPO, r"AsaApi_[0-9]+(?:\.[0-9]+)+\.zip", work)
            loader = work / "loader"
            stage(archive, loader, (LOADER, API_DLL, "config.json"), (
                "ArkApi/pdbignores.txt", "ArkApi/AsaApi.pdb", "AsaApiLoader.pdb",
                "libcrypto-3-x64.dll", "libssl-3-x64.dll", "msdia140.dll", "msvcp140.dll",
            ))
            install_files(loader, win64, preserve_existing=True, last=(API_DLL, LOADER))
            print(f"Installed AsaApi in {win64}")
        else:
            print("Keeping the existing AsaApi installation.")
        plugins = win64 / "ArkApi/Plugins"
        install_files(plugin, plugins, last=(PLUGIN_DLL,))
        print(f"Installed LivePositions in {plugins / 'LivePositions'}")
    print("Start ARK with AsaApiLoader.exe from Win64, using the same arguments and "
          "the same Wine/Proton setup (if applicable). No launch settings were changed.")


def main():
    parser = argparse.ArgumentParser(description="Install LivePositions on a stopped ASA dedicated server.")
    parser.add_argument("server_root", type=Path, help="dedicated server folder containing ShooterGame")
    asaapi = parser.add_mutually_exclusive_group()
    asaapi.add_argument("--with-asaapi", action="store_true", help="download official AsaApi if missing")
    asaapi.add_argument("--asaapi-zip", type=Path, help="install missing AsaApi from a local release ZIP")
    parser.add_argument("--plugin-zip", type=Path, help="use a local LivePositions release ZIP")
    args = parser.parse_args()
    try:
        install(args.server_root, args.with_asaapi, args.asaapi_zip, args.plugin_zip)
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        parser.exit(1, f"Plugin setup failed: {exc}\n")


if __name__ == "__main__":
    main()
