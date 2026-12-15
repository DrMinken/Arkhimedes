import json
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from arkhimedes import rcon, setup_ark


class FreshServerTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "LAN party"

    def configure(self):
        return setup_ark.configure(self.root, "Friday ARK", "Ragnarok_WP", 13,
                                   "pvp", 7781, 8792, False, "friends-only")

    def test_map_slots_mode_and_password_reach_the_correct_files(self):
        settings = self.configure()
        ini = (self.root / setup_ark.INI).read_text()
        self.assertIn("ServerPVE=False\n", ini)
        self.assertIn("ServerPassword=friends-only\n", ini)
        server = json.loads((self.root / "config/server.json").read_text())
        agent = json.loads((self.root / "config/agent.json").read_text())
        self.assertFalse(server["public"])
        self.assertEqual(agent["server_url"], "http://127.0.0.1:8792")
        self.assertEqual(agent["key"], server["key"])
        self.assertNotEqual(server["key"], "friends-only")
        self.assertEqual(Path(agent["save_dir"]).name, "Ragnarok_WP")
        exe = self.root / setup_ark.WIN64 / setup_ark.GAME_EXE
        exe.parent.mkdir(parents=True)
        exe.touch()
        with patch.object(setup_ark, "runtime", return_value=[]):
            command = setup_ark.game_command(self.root, settings)
        self.assertEqual(command[:4], [str(exe), "Ragnarok_WP?SessionName=Friday ARK?RCONEnabled=True?RCONPort=27020",
                                       "-port=7781", "-WinLiveMaxPlayers=13"])
        self.assertNotIn("friends-only", " ".join(command))
        self.assertGreater(len(setup_ark.admin_password(self.root)), 20)
        self.assertNotIn(setup_ark.admin_password(self.root), " ".join(command))

    def test_backup_keeps_live_world_profiles_and_tribes_only(self):
        settings = self.configure()
        world = self.root / setup_ark.SAVED / "SavedArks/Ragnarok_WP"
        for name in ("Ragnarok_WP.ark", "Ragnarok_WP_13.12.2026_07.40.36.ark", "abc.arkprofile",
                     "abc.profilebak", "123.arktribe", "123.tribebak"):
            (world / name).write_text(name)
        folder = self.root / "backups"
        folder.mkdir()
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            (folder / f"Ragnarok_WP-{day}_0400.zip").touch()
        archive = setup_ark.backup_saves(self.root, dict(settings, backups=2))
        with zipfile.ZipFile(archive) as zipped:
            self.assertEqual(sorted(zipped.namelist()), ["Ragnarok_WP/123.arktribe", "Ragnarok_WP/Ragnarok_WP.ark",
                                                         "Ragnarok_WP/abc.arkprofile"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["Ragnarok_WP-2026-01-03_0400.zip", archive.name])

    def test_refuses_to_change_an_existing_installation(self):
        self.root.mkdir()
        existing = self.root / "existing-save.ark"
        existing.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "empty folder"):
            self.configure()
        self.assertEqual(list(self.root.iterdir()), [existing])
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_steamcmd_requests_the_windows_depot_and_checks_the_result(self):
        exe = self.root / "steamcmd/steamcmd.sh"
        with patch.object(setup_ark, "steamcmd", return_value=exe), \
                patch.object(setup_ark.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "without installing"):
                setup_ark.download_game(self.root)
        run.assert_called_once_with(
            [str(exe), "+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1",
             "+@sSteamCmdForcePlatformType", "windows", "+force_install_dir", str(self.root / "ark"),
             "+login", "anonymous", "+app_update", "2430930", "validate", "+quit"],
            cwd=exe.parent, check=True,
        )


class DailyRestartTests(unittest.TestCase):
    def test_restart_time_is_next_occurrence_and_accepts_off(self):
        import datetime
        self.assertEqual(setup_ark.restart_time("4:00"), "04:00")
        self.assertEqual(setup_ark.restart_time("OFF"), "off")
        with self.assertRaises(ValueError):
            setup_ark.restart_time("25:00")
        at = datetime.datetime(2026, 12, 15, 3, 59)
        self.assertEqual(setup_ark.seconds_until("04:00", at), 60)
        self.assertEqual(setup_ark.seconds_until("04:00", at.replace(hour=4, minute=0)), 86400)

    def test_restart_warns_players_only_when_there_is_time_left(self):
        clock = [1000.0]

        class Game:
            timeouts = []

            def wait(self, timeout):
                self.timeouts.append(round(timeout))
                clock[0] += timeout
                raise subprocess.TimeoutExpired("ark", timeout)
        said = []
        with patch.object(setup_ark, "seconds_until", return_value=330), \
                patch.object(setup_ark.time, "monotonic", lambda: clock[0]):
            self.assertIsNone(setup_ark.wait_for_restart(Game(), {"restart": "04:00"}, said.append))
        self.assertEqual(Game.timeouts, [30, 240, 60])
        self.assertEqual([m.split(" in ")[1].split(".")[0] for m in said], ["5 minutes", "1 minute"])

    def test_rcon_authenticates_then_sends_the_command(self):
        def reply(conn, request_id, kind, body=b""):
            data = struct.pack("<ii", request_id, kind) + body + b"\0\0"
            conn.sendall(struct.pack("<i", len(data)) + data)

        def read(conn):
            size = struct.unpack("<i", conn.recv(4))[0]
            return struct.unpack("<ii", conn.recv(size)[:8])

        def serve(listener, received):
            conn, _ = listener.accept()
            with conn:
                request_id, _ = read(conn)
                reply(conn, request_id, 0)
                reply(conn, request_id, 2)
                received.append(read(conn))
                reply(conn, received[-1][0], 0, b"Server received, But no response!!")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            received = []
            worker = threading.Thread(target=serve, args=(listener, received))
            worker.start()
            answer = rcon.command(listener.getsockname()[1], "secret", "Broadcast hi")
            worker.join()
        self.assertEqual(answer, "Server received, But no response!!")
        self.assertEqual(received, [(2, 2)])

    def test_nightly_update_downloads_only_a_newer_build(self):
        root = Path("/srv/lan")
        with patch.object(setup_ark, "installed_build", return_value={"build": "100"}), \
                patch.object(setup_ark, "latest_build", return_value={"build": "100"}), \
                patch.object(setup_ark, "download_game") as download:
            self.assertFalse(setup_ark.nightly_update(root, {"plugin": False}))
        download.assert_not_called()
        with patch.object(setup_ark, "installed_build", return_value={"build": "100"}), \
                patch.object(setup_ark, "latest_build", return_value={"build": "101"}), \
                patch.object(setup_ark, "download_game") as download, \
                patch("arkhimedes.update_ark.refresh_asaapi") as asaapi:
            self.assertTrue(setup_ark.nightly_update(root, {"plugin": True}))
        download.assert_called_once_with(root)
        asaapi.assert_called_once_with(root / "ark")
