import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from arkhimedes import setup_ark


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
        self.assertEqual(command[:4], [str(exe), "Ragnarok_WP?SessionName=Friday ARK",
                                       "-port=7781", "-WinLiveMaxPlayers=13"])
        self.assertNotIn("friends-only", " ".join(command))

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
