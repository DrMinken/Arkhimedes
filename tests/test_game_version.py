import tempfile
import unittest
from pathlib import Path

from arkhimedes import agent, server


class GameVersionTests(unittest.TestCase):
    def test_agent_reads_installed_build_and_running_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "steamapps").mkdir()
            (root / "steamapps/appmanifest_2430930.acf").write_text(
                '"AppState"\n{\n\t"LastUpdated"\t\t"1797298761"\n\t"buildid"\t\t"27369476"\n}\n')
            logs = root / "ShooterGame/Saved/Logs"
            logs.mkdir(parents=True)
            (logs / "ShooterGame.log").write_text("[2026.12.15-02.11.32:031][  0]ARK Version: 101.27\n")
            cfg = {"save_dir": str(root / "ShooterGame/Saved/SavedArks/Dragontopia_WP"), "log_dir": str(logs)}
            self.assertEqual(agent.installed_build(cfg),
                             {"build": "27369476", "updated": 1797298761, "version": "101.27"})

    def test_update_flag_only_for_a_newer_steam_build(self):
        ev = {"t": 1, "build": "100", "version": "101.27", "latest": "101", "latest_version": "101.28"}
        self.assertTrue(server.game_status(ev)["update"])
        self.assertEqual(server.game_status(ev)["latest_version"], "101.28")
        same = dict(ev, latest="100")
        self.assertFalse(server.game_status(same)["update"])
        self.assertIsNone(server.game_status(same)["latest_version"])
        self.assertFalse(server.game_status(dict(ev, latest=None))["update"])
        self.assertIsNone(server.game_status(None))


if __name__ == "__main__":
    unittest.main()
