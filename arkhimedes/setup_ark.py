"""Guided setup for a new ARK: Survival Ascended LAN server."""

import argparse
import datetime
import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from . import rcon, ui
from .agent import installed_build, latest_build
from .install_plugin import LOADER, install as install_plugin, stage

# Official ARK: Survival Ascended maps shipped in the dedicated server app, in release order.
MAPS = {
    "The Island": "TheIsland_WP",
    "Scorched Earth": "ScorchedEarth_WP",
    "The Center": "TheCenter_WP",
    "Aberration": "Aberration_WP",
    "Extinction": "Extinction_WP",
    "Astraeos": "Astraeos_WP",
    "Ragnarok": "Ragnarok_WP",
    "Valguero": "Valguero_WP",
    "Lost Colony": "LostColony_WP",
    "Genesis: Part 1": "Genesis_WP",
    "Dragontopia": "Dragontopia_WP",
}
PAID = {"Astraeos", "Lost Colony", "Dragontopia"}
APP = "2430930"
BOOTSTRAP = "https://steamcdn-a.akamaihd.net/client/installer/"
WINDOWS = sys.platform == "win32"
CHECKOUT = Path(__file__).resolve().parents[1]
SAVED = Path("ark/ShooterGame/Saved")
WIN64 = Path("ark/ShooterGame/Binaries/Win64")
GAME_EXE = "ArkAscendedServer.exe"
INI = SAVED / "Config/WindowsServer/GameUserSettings.ini"
DEFAULT_FOLDER = Path.home() / "Arkhimedes-LAN"
RCON_PORT = 27020
WARN_MINUTES = (10, 5, 1)


def prompt(label, default, parse=str):
    while True:
        value = input(f"  {ui.icon('❓', '?')}  {label} [{default}]: ").strip() or str(default)
        try:
            return parse(value)
        except ValueError as exc:
            ui.warn(str(exc))


def number(low, high):
    def parse(value):
        if not value.isascii() or not value.isdecimal() or not low <= int(value) <= high:
            raise ValueError(f"Enter a whole number from {low} to {high}.")
        return int(value)
    return parse


def choice(*values):
    def parse(value):
        value = value.lower()
        if value not in values:
            raise ValueError(f"Choose {' or '.join(values)}.")
        return value
    return parse


def server_name(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,59}", value):
        raise ValueError("Use 1-60 letters, numbers, spaces, dots, dashes or underscores.")
    return value


def restart_time(value):
    value = value.strip().lower()
    if value in ("off", "no", "n"):
        return "off"
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", value):
        raise ValueError("Use a 24-hour time like 04:00, or off.")
    hour, minute = value.split(":")
    return f"{int(hour):02d}:{minute}"


def seconds_until(at, now=None):
    now = now or datetime.datetime.now()
    hour, minute = map(int, at.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return (target - now).total_seconds()


def write_private(path, text):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as file:
        file.write(text)


def write_json(path, value):
    write_private(path, json.dumps(value, indent=2) + "\n")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def configure(root, name, map_id, players, mode, game_port, web_port, plugin, join_password, restart="04:00"):
    if game_port == 27014 or game_port == 27015:
        raise ValueError("Choose a game port other than 27014 or 27015 (Steam query port).")
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise ValueError(f"Choose a new or empty folder; refusing to change {root}.")
    key = secrets.token_urlsafe(24)
    config = root / "config"
    config.mkdir(parents=True)
    for folder in (INI.parent, SAVED / "Logs", SAVED / "SavedArks" / map_id):
        (root / folder).mkdir(parents=True)
    write_private(root / INI, f"[ServerSettings]\nServerPVE={'True' if mode == 'pve' else 'False'}\n"
                  f"ServerPassword={join_password}\n"
                  f"ServerAdminPassword={secrets.token_urlsafe(18)}\nRCONEnabled=True\nRCONPort={RCON_PORT}\n")
    write_json(config / "server.json", dict(
        key=key, port=web_port, public=False, db=str(root / "data/stats.db"),
        maps_dir=str(root / "data/maps"), species_dir=str(root / "data/species"),
    ))
    write_json(config / "agent.json", dict(
        key=key, server_url=f"http://127.0.0.1:{web_port}", instance=name,
        log_dir=str(root / SAVED / "Logs"), save_dir=str(root / SAVED / "SavedArks" / map_id),
        state=str(root / "data/agent-state.json"),
    ))
    settings = dict(name=name, map=map_id, players=players, game_port=game_port, plugin=plugin,
                    restart=restart, auto_update=True, backups=7, rcon_port=RCON_PORT)
    write_json(config / "ark.json", settings)
    return settings


def steamcmd(directory):
    executable = directory / ("steamcmd.exe" if WINDOWS else "steamcmd.sh")
    if executable.is_file():
        ui.ok("SteamCMD found")
        return executable
    ui.info("Downloading SteamCMD from Valve")
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="arkhimedes-steamcmd-") as temp:
        work = Path(temp)
        archive = work / ("steamcmd.zip" if WINDOWS else "steamcmd_linux.tar.gz")
        with urllib.request.urlopen(BOOTSTRAP + archive.name, timeout=60) as response, archive.open("wb") as out:
            shutil.copyfileobj(response, out)
        if WINDOWS:
            stage(archive, directory, (executable.name,))
        else:
            with tarfile.open(archive, "r:gz") as tar:
                # Only the known Valve bootstrap files, never archive-controlled destinations.
                for name in ("linux32/steamcmd", "linux32/steamerrorreporter", "linux32/libstdc++.so.6",
                             "linux32/crashhandler.so", executable.name):
                    member = tar.getmember(name)
                    if not member.isfile():
                        raise ValueError(f"Unexpected SteamCMD archive entry: {name}")
                    target = directory / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source = tar.extractfile(member)
                    if source is None:
                        raise ValueError(f"Cannot read SteamCMD archive entry: {name}")
                    with source, target.open("wb") as out:
                        shutil.copyfileobj(source, out)
                    target.chmod(0o755)
    ui.ok("SteamCMD downloaded")
    return executable


def download_game(root):
    exe = steamcmd(root / "steamcmd")
    command = [str(exe), "+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1",
               "+@sSteamCmdForcePlatformType", "windows", "+force_install_dir", str(root / "ark"),
               "+login", "anonymous", "+app_update", APP, "validate", "+quit"]
    ui.info(f"Downloading/updating the ARK dedicated server (Steam app {APP}). This can take a while")
    try:
        subprocess.run(command, cwd=exe.parent, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        hint = " On Linux, ensure the 32-bit SteamCMD libraries are installed (e.g. lib32gcc-s1 on Debian/Ubuntu)." if not WINDOWS else ""
        raise RuntimeError(f"SteamCMD could not install/update app {APP}: {exc}.{hint}") from exc
    if not (root / WIN64 / GAME_EXE).is_file():
        raise RuntimeError("SteamCMD finished without installing ArkAscendedServer.exe. Check the download output.")
    ui.ok("ARK dedicated server is installed and up to date")


def runtime():
    if WINDOWS:
        return []
    wine = shutil.which("wine")
    if not wine:
        raise RuntimeError("Install 64-bit Wine before starting ARK on Linux.")
    xvfb = shutil.which("xvfb-run")
    if not xvfb or not shutil.which("xauth"):
        raise RuntimeError("Install xvfb and xauth to run Wine without a desktop display.")
    return [xvfb, "-a", wine]


def game_command(root, settings):
    exe = LOADER if settings["plugin"] else GAME_EXE
    target = root / WIN64 / exe
    if not target.is_file():
        raise RuntimeError(f"Missing {target}. Run the update command while ARK is stopped.")
    map_id = settings["map"]
    if map_id not in MAPS.values():
        raise ValueError(f"Unsupported map in ark.json: {map_id}")
    return [*runtime(), str(target), f'{map_id}?SessionName={server_name(settings["name"])}'
            f'?RCONEnabled=True?RCONPort={int(settings.get("rcon_port", RCON_PORT))}',
            f'-port={int(settings["game_port"])}', f'-WinLiveMaxPlayers={int(settings["players"])}',
            "-ServerGameLog", "-ServerGameLogIncludeTribeLogs", "-log"]


def _children(pid):
    """All descendant process IDs on Linux (the game runs under xvfb-run and Wine)."""
    parents = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
        except (OSError, IndexError):
            continue
        parents.setdefault(int(fields[1]), []).append(int(stat.parent.name))
    found, todo = [], [pid]
    while todo:
        for child in parents.get(todo.pop(), []):
            found.append(child)
            todo.append(child)
    return found


def _is_ark(pid):
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    return any(exe.encode() in cmdline for exe in (GAME_EXE, LOADER))


def stop_game(game, timeout=180):
    """Ask ARK to shut down like Ctrl+C in its console (it saves the world), then wait for it."""
    if WINDOWS:
        game.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        targets = [pid for pid in _children(game.pid) if _is_ark(pid)]
        for pid in targets or [game.pid]:
            try:
                os.kill(pid, signal.SIGINT)
            except ProcessLookupError:
                pass
    try:
        return game.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        ui.warn("ARK did not stop in time; ending it")
        if not WINDOWS:
            for pid in _children(game.pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        game.kill()
        return game.wait()


def admin_password(root):
    try:
        text = (root / INI).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    match = re.search(r"^ServerAdminPassword=(.+?)\s*$", text, re.M)
    return match.group(1) if match else None


def tell_players(root, settings, text):
    """Show a message on every player's screen; a failure never blocks the restart."""
    password = admin_password(root)
    if not password:
        return False
    try:
        rcon.command(int(settings.get("rcon_port", RCON_PORT)), password, f"Broadcast {text}")
        return True
    except (OSError, ValueError, struct.error) as exc:
        ui.warn(f"Could not message players over RCON ({exc})")
        return False


def wait_for_restart(game, settings, warn):
    """Wait until the daily restart time, warning players before it.

    Returns ARK's exit status if it stops by itself first, otherwise None."""
    deadline = time.monotonic() + seconds_until(settings["restart"])
    for minutes in (*WARN_MINUTES, 0):
        left = deadline - time.monotonic() - minutes * 60
        if minutes and left < 0:
            continue  # ARK started too close to the restart for this warning
        try:
            return game.wait(timeout=max(0, left))
        except subprocess.TimeoutExpired:
            pass
        if minutes:
            warn(f"Daily server restart in {minutes} minute{'s' if minutes > 1 else ''}. "
                 "The world is saved first; find a safe spot.")
    return None


def backup_saves(root, settings):
    """Zip the live world, player profiles and tribes; keep the newest `backups` archives."""
    keep = int(settings.get("backups", 7))
    world = root / SAVED / "SavedArks" / settings["map"]
    files = [world / f"{settings['map']}.ark", *world.glob("*.arkprofile"), *world.glob("*.arktribe")]
    files = [f for f in files if f.is_file()]
    if keep <= 0 or not files:
        return None
    folder = root / "backups"
    folder.mkdir(exist_ok=True)
    archive = folder / f"{settings['map']}-{datetime.datetime.now():%Y-%m-%d_%H%M}.zip"
    part = archive.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as zipped:
        for file in files:
            zipped.write(file, file.relative_to(world.parent))
    part.replace(archive)
    for old in sorted(folder.glob(f"{settings['map']}-*.zip"))[:-keep]:
        old.unlink()
    return archive


def nightly_update(root, settings):
    """Update ARK (and AsaApi with it) only when Steam has a newer build; never blocks the restart."""
    from .update_ark import refresh_asaapi
    have = installed_build({"ark_root": str(root / "ark"), "log_dir": str(root / SAVED / "Logs")}) or {}
    try:
        latest = latest_build()
    except (OSError, ValueError, KeyError) as exc:
        ui.warn(f"Could not check Steam for ARK updates ({exc}); restarting the current version")
        return False
    if have.get("build") == latest["build"]:
        ui.ok(f"ARK is up to date (build {latest['build']})")
        return False
    try:
        download_game(root)
        if settings.get("plugin"):
            refresh_asaapi(root / "ark")
    except (RuntimeError, ValueError, OSError, KeyError, BadZipFile) as exc:
        ui.warn(f"Nightly update failed ({exc}); restarting the current version")
        return False
    return True


def launch(root):
    settings = read_json(root / "config/ark.json")
    command = game_command(root, settings)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    if not WINDOWS:
        env.update(WINEPREFIX=str(root / "wine"), WINEARCH="win64")
    children = []
    game = None
    log_path = root / "arkhimedes.log"
    web_port = int(read_json(root / "config/server.json")["port"])
    with socket.socket() as check:
        if not WINDOWS:
            check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(("0.0.0.0", web_port))
    with log_path.open("a", encoding="utf-8") as log:
        try:
            for role in ("server", "agent"):
                children.append(subprocess.Popen(
                    [sys.executable, "-m", "arkhimedes", role, str(root / f"config/{role}.json")],
                    cwd=CHECKOUT, env=env, stdout=log, stderr=subprocess.STDOUT,
                ))
            for _ in range(50):
                if any(child.poll() is not None for child in children):
                    raise RuntimeError(f"Arkhimedes stopped during startup. Check {log_path}.")
                try:
                    with socket.create_connection(("127.0.0.1", web_port), timeout=0.2):
                        break
                except ConnectionRefusedError:
                    time.sleep(0.2)
            else:
                raise RuntimeError(f"The stats page did not start. Check {log_path}.")
            flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {}
            while True:
                game = subprocess.Popen(command, cwd=root / WIN64, env=env, **flags)
                if settings.get("restart", "off") == "off":
                    status = game.wait()
                else:
                    status = wait_for_restart(game, settings, lambda text: tell_players(root, settings, text))
                if status is None:
                    ui.info(f"Scheduled restart ({settings['restart']}): saving and stopping ARK")
                    tell_players(root, settings, "Restarting now. See you in a few minutes!")
                    stop_game(game)
                    try:
                        archive = backup_saves(root, settings)
                        if archive:
                            ui.ok(f"World backed up to {archive}")
                    except OSError as exc:
                        ui.warn(f"World backup failed ({exc}); continuing")
                    if settings.get("auto_update", True):
                        nightly_update(root, settings)
                    command = game_command(root, settings)
                    ui.info("Starting ARK again")
                    continue
                return status if status >= 0 else 128 - status
        except KeyboardInterrupt:
            if game is not None:
                if WINDOWS:  # the game has its own console group, so pass the interrupt on
                    return stop_game(game, timeout=90)
                # The terminal or systemd sends the interrupt to the game as well.
                return game.wait(timeout=90)
            return 0
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate()
                child.wait()


def register_startup(root):
    label = "arkhimedes-lan-" + hashlib.sha256(os.fsencode(root)).hexdigest()[:10]
    # Startup managers don't inherit the caller's working directory.
    entry = root / "autostart.py"
    write_private(entry, f"import runpy, sys\nsys.path.insert(0, {str(CHECKOUT)!r})\n"
                  f"sys.argv[1:] = {['start', '--folder', str(root)]!r}\n"
                  "runpy.run_module('arkhimedes.setup_ark', run_name='__main__')\n")
    command = [sys.executable, str(entry)]
    if WINDOWS:
        user = subprocess.check_output(["whoami"], text=True).strip()
        subprocess.run(["schtasks", "/Create", "/TN", label, "/SC", "ONLOGON", "/RU", user, "/IT",
                        "/TR", subprocess.list2cmdline(command)], check=True)
        ui.ok(f"Windows sign-in task created: {label}")
        ui.setting("🔁", "Starts", "when you sign in (or run it from Task Scheduler)")
    else:
        def quote(value):
            return json.dumps(str(value), ensure_ascii=False).replace("%", "%%")
        units = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"
        units.mkdir(parents=True, exist_ok=True)
        service = units / f"{label}.service"
        write_private(service, f"[Unit]\nDescription=Arkhimedes LAN party server\n\n"
                      "[Service]\n"
                      f"ExecStart={' '.join(map(quote, command)).replace('$', '$$')}\n"
                      "KillSignal=SIGINT\nTimeoutStopSec=120\nRestart=on-failure\nRestartSec=10\n"
                      "\n[Install]\nWantedBy=default.target\n")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", service.name], check=True)
        ui.ok(f"Startup service enabled: {service.name}")
        ui.setting("▶️", "Start", f"systemctl --user start {service.name}")
        ui.setting("⏹️", "Stop", f"systemctl --user stop {service.name}")
        ui.setting("🔁", "Start at boot without login", f"sudo loginctl enable-linger {getpass.getuser()}")


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))  # Select a local route; no datagram is sent.
            return sock.getsockname()[0]
        except OSError:
            ui.warn("No LAN address detected. Replace localhost with this PC's LAN IP on other devices.")
            return "localhost"


def setup(root):
    ui.banner("ARK: Survival Ascended LAN party server + live stats dashboard")
    ui.setting("🖥️", "Platform", "Windows" if WINDOWS else "Linux (Wine)")
    ui.setting("📁", "Install folder", str(root))
    ui.setting("🛡️", "Firewall and router", "not changed")
    ui.heading("🗺️", "Choose a map")
    for i, title in enumerate(MAPS, start=1):
        print(f"     {i:>2}. {title}" + (ui.paint("  (paid DLC)", "33") if title in PAID else ""))
    print(ui.paint("     Paid DLC maps: the server is free, but every player must own the map.", "2"))
    title = list(MAPS)[prompt("Map number", 1, number(1, len(MAPS))) - 1]
    map_id = MAPS[title]
    ui.heading("⚙️", "Server settings")
    name = prompt("Server name shown in ARK", "Arkhimedes LAN", server_name)
    players = prompt("Maximum players", 12, number(1, 70))
    mode = prompt("Game mode (pve/pvp)", "pve", choice("pve", "pvp"))
    while True:
        join_password = getpass.getpass(f"  {ui.icon('🔒', '?')}  Player join password (hidden; Enter for none): ")
        if not join_password or re.fullmatch(r"[A-Za-z0-9._-]{1,64}", join_password):
            break
        ui.warn("Use up to 64 letters, numbers, dots, underscores or dashes.")
    game_port = prompt("Game port (UDP)", 7777, number(1024, 65534))
    web_port = prompt("Stats port (TCP)", 8791, number(1024, 65535))
    plugin = prompt("Install optional AsaApi and LivePositions (y/n)", "n", choice("y", "n")) == "y"
    autostart = prompt("Register automatic startup (y/n)", "n", choice("y", "n")) == "y"
    restart = prompt("Daily restart + ARK update check (24h time, or off)", "04:00", restart_time)

    ui.heading("📋", "Using these settings")
    ui.setting("🗺️", "Map", title + (" (paid DLC)" if title in PAID else ""))
    ui.setting("🏷️", "Server name", name)
    ui.setting("👥", "Max players", str(players))
    ui.setting("⚔️", "Game mode", {"pve": "PvE", "pvp": "PvP"}[mode])
    ui.setting("🔒", "Join password", "set" if join_password else "none")
    ui.setting("🎮", "Game port", f"{game_port}/udp")
    ui.setting("📊", "Stats port", f"{web_port}/tcp")
    ui.setting("🧩", "Live map plugin", "AsaApi + LivePositions" if plugin else "off")
    ui.setting("🔁", "Automatic startup",
               ("Windows sign-in task" if WINDOWS else "systemd user service") if autostart else "off")
    ui.setting("🌙", "Daily restart", f"{restart}, updates ARK when Steam has a new build" if restart != "off" else "off")
    ui.setting("📁", "Install folder", str(root))
    print(f"\n  {ui.icon('🚀', '>>')}  " + ui.paint("Creating an ARK: Survival Ascended LAN server using the above settings", "1;32"))
    if prompt("Download and configure now (y/n)", "y", choice("y", "n")) == "n":
        ui.warn("Setup cancelled; no files were changed.")
        return
    print()
    runtime()
    ui.ok("Runtime requirements found" + ("" if WINDOWS else " (Wine, xvfb, xauth)"))
    settings = configure(root, name, map_id, players, mode, game_port, web_port, plugin, join_password, restart)
    ui.ok("Server, dashboard and agent configuration written")
    update(root, settings)
    if autostart:
        register_startup(root)
    ui.heading("🎉", "Your LAN server is ready")
    show_details(root, settings)


def update(root, settings):
    from .update_ark import running
    if running(root / "ark"):
        raise RuntimeError("ARK is still running. Stop it first (systemctl --user stop arkhimedes-lan-*), "
                           "then update.")
    download_game(root)
    if settings["plugin"] and not (root / WIN64 / LOADER).is_file():
        ui.info("Installing AsaApi and LivePositions")
        install_plugin(root / "ark", with_asaapi=True)
        ui.ok("AsaApi and LivePositions installed")


def show_details(root, settings):
    launcher = "py -3" if WINDOWS else "python3"
    web_port = read_json(root / "config/server.json")["port"]
    game_port = settings["game_port"]
    ui.setting("▶️", "Start now", f'{launcher} -m arkhimedes.setup_ark start --folder "{root}"')
    ui.setting("🌐", "Stats page (after starting)", f"http://{lan_address()}:{web_port}/")
    ui.setting("🧱", "LAN firewall", f"UDP {game_port} (game), TCP {web_port} (stats, LAN only)")
    ui.setting("📡", "If Steam discovery needs them", f"UDP {game_port + 1} (peer), UDP 27015 (query)")
    ui.setting("🔐", "RCON", f"TCP {settings.get('rcon_port', RCON_PORT)}, admin password in the INI below. "
               "Don't forward it on your router")
    restart = settings.get("restart", "off")
    ui.setting("🌙", "Daily restart", f"{restart}: warns players 10/5/1 min before, saves, backs up the world, "
               "updates ARK if needed, starts again" if restart != "off" else "off")
    ui.setting("⬆️", "Update ARK by hand", f'{launcher} -m arkhimedes.setup_ark update --folder "{root}" (stop ARK first)')
    ui.heading("🗂️", "Config files")
    ui.setting("📄", "Name, map, player cap, daily restart, backups", str(root / "config/ark.json"))
    ui.setting("📄", "PvE/PvP, rates, join and admin passwords", str(root / INI))
    ui.setting("📄", "Stats and agent settings", str(root / "config"))
    ui.setting("💾", "World saves", str(root / SAVED / "SavedArks"))
    ui.setting("🗄️", f"Nightly backups (newest {settings.get('backups', 7)})", str(root / "backups"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("setup", "start", "update"), default="setup")
    parser.add_argument("--folder", type=Path, default=DEFAULT_FOLDER,
                        help="managed installation folder (default: ~/Arkhimedes-LAN)")
    args = parser.parse_args()
    root = args.folder.expanduser().resolve()
    try:
        if args.command == "setup":
            setup(root)
        elif args.command == "start":
            return launch(root)
        else:
            update(root, read_json(root / "config/ark.json"))
    except (RuntimeError, ValueError, OSError, KeyError, EOFError, BadZipFile, tarfile.TarError,
            subprocess.SubprocessError) as exc:
        parser.exit(1, f"ARK setup: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "\nARK setup interrupted.\n")


if __name__ == "__main__":
    sys.exit(main())
