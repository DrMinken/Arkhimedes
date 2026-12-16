"""Update an existing ARK: Survival Ascended dedicated server with SteamCMD.

Works for any ASA install (AscendedPanel, manual SteamCMD, the Arkhimedes LAN wizard): give the server
folder that contains ShooterGame, or let it read the folders from the Arkhimedes agent configs."""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from . import ui
from .agent import _version_parts, ark_root, installed_build, latest_build, official_version
from .install_plugin import API_DLL, ASAAPI_REPO, LOADER, fetch_release, install_files, stage
from .setup_ark import APP, GAME_EXE, WINDOWS, steamcmd

WIN64 = Path("ShooterGame/Binaries/Win64")
CONF = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "arkhimedes"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "arkhimedes"


def configured_roots():
    """ARK folders of every agent configured on this machine (installer and LAN wizard layouts)."""
    found = []
    for path in sorted(glob.glob(str(CONF / "agent*.json"))) + [str(Path.home() / "Arkhimedes-LAN/config/agent.json")]:
        try:
            cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            root = Path(ark_root(cfg)).resolve()
        except (OSError, ValueError, KeyError):
            continue
        if root not in found:
            found.append(root)
    return found


def running(root):
    """True while an ARK server process runs from this folder (Linux/Wine: /proc; Windows: any ARK process)."""
    names = (GAME_EXE, LOADER)
    if WINDOWS:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
        return any(name.lower() in out.lower() for name in names)
    marker = str(root / WIN64).replace("/", "\\").lower()
    for cmdline in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            args = Path(cmdline).read_bytes().decode(errors="replace").replace("\0", " ")
        except OSError:
            continue
        if any(name in args for name in names) and (str(root) in args or marker in args.lower()):
            return True
    return False


def app_update(root, steam_dir):
    exe = shutil.which("steamcmd") or steamcmd(steam_dir)
    command = [str(exe), "+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1",
               "+@sSteamCmdForcePlatformType", "windows", "+force_install_dir", str(root),
               "+login", "anonymous", "+app_update", APP, "validate", "+quit"]
    ui.info(f"Updating the ARK dedicated server in {root} (Steam app {APP})")
    subprocess.run(command, check=True)


def refresh_asaapi(root):
    """Install the newest AsaApi over the old one, keeping its config.json and all plugins."""
    win64 = root / WIN64
    with TemporaryDirectory(prefix="arkhimedes-asaapi-") as temp:
        work = Path(temp)
        archive = fetch_release(ASAAPI_REPO, r"AsaApi_[0-9]+(?:\.[0-9]+)+\.zip", work)
        loader = work / "loader"
        stage(archive, loader, (LOADER, API_DLL), (
            "ArkApi/pdbignores.txt", "ArkApi/AsaApi.pdb", "AsaApiLoader.pdb",
            "libcrypto-3-x64.dll", "libssl-3-x64.dll", "msdia140.dll", "msvcp140.dll",
        ))
        install_files(loader, win64, last=(API_DLL, LOADER))
    ui.ok(f"AsaApi updated to {archive.stem.split('_', 1)[-1]}")


def ask(question, default, yes):
    if yes:
        return default
    answer = input(f"  {ui.icon('❓', '?')}  {question} (y/n) [{'y' if default else 'n'}]: ").strip().lower()
    return answer.startswith("y") if answer else default


def update(root, yes=False, force=False, asaapi=None):
    if not (root / WIN64 / GAME_EXE).is_file():
        raise ValueError(f"{root} is not an ARK: Survival Ascended server folder (no {WIN64 / GAME_EXE}).")
    have = installed_build({"ark_root": str(root), "log_dir": str(root / "ShooterGame/Saved/Logs")}) or {}
    ui.heading("🦖", str(root))
    ui.setting("🏷️", "Running version", "v" + have["version"] if have.get("version") else "unknown")
    ui.setting("📦", "Installed build", have.get("build") or "unknown")
    try:
        latest = latest_build()
        ui.setting("🆕", "Newest Steam build", latest["build"])
    except (OSError, ValueError, KeyError) as exc:
        latest = {}
        ui.warn(f"Could not ask Steam for the newest build ({exc}); updating anyway.")
    if have.get("build") and have["build"] == latest.get("build") and not force:
        try:
            official = official_version()
        except (OSError, ValueError, TypeError):
            official = None
        if _version_parts(official) > _version_parts(have.get("version")) and _version_parts(have.get("version")):
            ui.warn(f"Official servers already run v{official}; the Steam build mirror is behind, updating anyway.")
        else:
            ui.ok("Already up to date (use --force to validate the files anyway)")
            return False
    if running(root):
        raise RuntimeError("ARK is still running from this folder. Stop it first (it saves the world on "
                           "shutdown), then run the update again.")
    if not ask("Update the ARK server now", True, yes):
        ui.warn("Skipped")
        return False
    app_update(root, DATA / "steamcmd")
    after = installed_build({"ark_root": str(root), "log_dir": "/nonexistent"}) or {}
    ui.ok(f"ARK server updated: build {have.get('build') or '?'} → {after.get('build') or '?'}")
    if (root / WIN64 / LOADER).is_file():
        if asaapi is None:
            asaapi = ask("Also update AsaApi to its newest release (recommended after ARK updates)", True, yes)
        if asaapi:
            refresh_asaapi(root)
        ui.info("If ARK fails to start with AsaApiLoader.exe after a big update, start ArkAscendedServer.exe "
                "until AsaApi releases a matching version.")
    ui.ok("Start the ARK server again; the dashboard shows the new version after the next hourly check "
          "(or restart the agent to check now)")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="*", type=Path,
                        help="ARK server folders containing ShooterGame (default: from the agent configs)")
    parser.add_argument("-y", "--yes", action="store_true", help="answer yes to every question")
    parser.add_argument("--force", action="store_true", help="run SteamCMD even when already up to date")
    parser.add_argument("--no-asaapi", dest="asaapi", action="store_false", default=None,
                        help="leave AsaApi as it is")
    args = parser.parse_args()
    roots = [p.expanduser().resolve() for p in args.folders] or configured_roots()
    ui.banner("ARK: Survival Ascended server updater")
    if not roots:
        parser.exit(1, "No ARK folder given and no Arkhimedes agent config found. "
                       "Usage: python3 -m arkhimedes.update_ark /path/to/ark-server\n")
    try:
        for root in roots:
            update(root, args.yes, args.force, args.asaapi)
    except (RuntimeError, ValueError, OSError, KeyError, BadZipFile, subprocess.SubprocessError) as exc:
        parser.exit(1, f"ARK update: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "\nARK update interrupted.\n")


if __name__ == "__main__":
    sys.exit(main())
