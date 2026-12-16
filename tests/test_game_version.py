import tempfile
import unittest
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

from arkhimedes import agent, patch_notes, server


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

    def test_update_flag_for_newer_steam_build_or_official_version(self):
        ev = {"t": 1, "build": "100", "version": "101.27", "latest": "101", "latest_version": "101.28"}
        self.assertTrue(server.game_status(ev)["update"])
        self.assertEqual(server.game_status(ev)["latest_version"], "101.28")
        same = dict(ev, latest="100", latest_version=None)
        self.assertFalse(server.game_status(same)["update"])
        self.assertIsNone(server.game_status(same)["latest_version"])
        self.assertTrue(server.game_status(dict(ev, latest="100"))["update"])
        self.assertFalse(server.game_status(dict(ev, latest=None, latest_version="101.27"))["update"])
        self.assertIsNone(server.game_status(None))

    def test_patch_heading_must_match_a_server_version_in_the_post(self):
        forum = b"""
        <h2>v101.28 - Page title</h2>
        <div data-role="commentContent">
            <p><strong>Current network version: v101.28</strong></p>
            <p><strong>v101.28 - Client update</strong></p>
            <div><p><strong><u>v101.280 - Dedicated server update</u></strong></p></div>
            <p><strong><u>v101.27</u> - Server &amp; client update</strong></p>
            <p>v101.28 was mentioned in the post body.</p>
        </div>
        """
        with patch.object(patch_notes.urllib.request, "urlopen", side_effect=lambda *a, **k: BytesIO(forum)):
            self.assertIsNone(patch_notes.fetch_heading("101.28"))
            self.assertEqual(patch_notes.fetch_heading("101.27"), "v101.27 - Server & client update")

    def test_changelog_for_update_never_uses_installed_version_notes(self):
        ev = {"build": "100", "version": "101.27", "notes_heading": "v101.27 - Server update"}
        self.assertEqual(server.game_status(dict(ev, latest="101"))["patch_notes"],
                         {"version": None, "url": patch_notes.TOPIC})
        self.assertEqual(server.game_status(dict(ev, latest="101", latest_version="101.28"))["patch_notes"],
                         {"version": None, "url": patch_notes.TOPIC})
        installed = server.game_status(dict(ev, latest="100"))["patch_notes"]
        self.assertEqual(installed["version"], "101.27")
        self.assertEqual(unquote(installed["url"]), patch_notes.TOPIC + "#:~:text=v101.27 - Server update")

    def test_update_check_retries_until_matching_notes_are_published(self):
        have = {"version": "101.27", "build": "100", "updated": 1}
        cfg, known = {"server_url": "http://localhost", "key": "test-key"}, {}
        with patch.object(agent, "installed_build", return_value=have), \
                patch.object(agent, "latest_build", return_value={"build": "101"}), \
                patch.object(agent, "official_version", side_effect=["101.26", "101.28"]), \
                patch.object(patch_notes, "fetch_heading", side_effect=[None, "v101.28 - Server update"]) as fetch, \
                patch.object(agent, "post"):
            first, second, third, fourth = (agent.game_version(cfg, "Hog3", known) for _ in range(4))
        self.assertIsNone(first["latest_version"])
        self.assertIsNone(server.game_status(second)["patch_notes"]["version"])
        self.assertEqual(server.game_status(third)["patch_notes"]["version"], "101.28")
        self.assertNotEqual(second["id"], third["id"])
        self.assertEqual(third["id"], fourth["id"])
        self.assertEqual([call.args for call in fetch.call_args_list], [("101.28",), ("101.28",)])

    def test_official_servers_flag_update_when_steam_mirror_is_stale(self):
        cfg = {"server_url": "http://localhost", "key": "test-key"}
        with patch.object(agent, "installed_build", return_value={"version": "101.27", "build": "100", "updated": 1}), \
                patch.object(agent, "latest_build", return_value={"build": "100"}), \
                patch.object(agent, "official_version", return_value="102.6"), \
                patch.object(patch_notes, "fetch_heading", return_value=None), patch.object(agent, "post"):
            game = server.game_status(agent.game_version(cfg, "Hog3", {}))
        self.assertTrue(game["update"])
        self.assertEqual(game["latest_version"], "102.6")
        with patch.object(agent, "installed_build", return_value={"version": "102.6", "build": "100", "updated": 1}), \
                patch.object(agent, "latest_build", return_value={"build": "100"}), \
                patch.object(agent, "official_version", return_value="102.6"), \
                patch.object(patch_notes, "fetch_heading", return_value=None), patch.object(agent, "post"):
            self.assertFalse(server.game_status(agent.game_version(cfg, "Hog3", {}))["update"])

    def test_changelog_lookup_error_preserves_update_notice(self):
        cfg = {"server_url": "http://localhost", "key": "test-key"}
        with patch.object(agent, "installed_build", return_value={"version": "101.27", "build": "100", "updated": 1}), \
                patch.object(agent, "latest_build", return_value={"build": "101"}), \
                patch.object(agent, "official_version", return_value="101.28"), \
                patch.object(patch_notes, "fetch_heading", side_effect=TimeoutError), \
                patch.object(agent, "post"), patch.object(agent.sys, "stderr", new_callable=StringIO) as log:
            game = server.game_status(agent.game_version(cfg, "Hog3", {}))
        self.assertTrue(game["update"])
        self.assertEqual(game["patch_notes"], {"version": None, "url": patch_notes.TOPIC})
        self.assertIn("agent patch-notes: TimeoutError", log.getvalue())


if __name__ == "__main__":
    unittest.main()
