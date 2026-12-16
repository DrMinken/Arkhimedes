import os
import shutil
import tempfile
import unittest

from arkhimedes import agent
from arkhimedes.server import MapImages, Store, clean_servers, clean_tabs, history_csv, servers_view, tribe_view
from arkhimedes.tribes import TribeLinks, tabs_for


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.dir, "stats.db"))
        self.store.ingest("A", [
            {"id": "1", "t": 100, "type": "tame", "player": "Rowan", "dino": "Snappy", "species": "Raptor", "level": 30},
            {"id": "2", "t": 200, "type": "death", "player": "Mira", "killer": "Raptor"},
            {"id": "3", "t": 300, "type": "perf", "fps": 30},
            {"id": "4", "t": 400, "type": "join", "name": "Rowan"},
        ], None)
        self.store.ingest("B", [{"id": "5", "t": 250, "type": "tame", "player": "Kai", "dino": "Bob",
                                 "species": "Dodo", "level": 1}], None)

    def tearDown(self):
        self.store.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_filters_search_values_not_keys_and_pages_newest_first(self):
        ids = lambda rows: [e["id"] for e in rows]  # noqa: E731
        self.assertEqual(ids(self.store.history(["A"])), ["4", "2", "1"])  # perf is not history
        self.assertEqual(ids(self.store.history(["A"], text="raptor")), ["2", "1"])
        self.assertEqual(ids(self.store.history(["A"], text="type")), [])
        self.assertEqual(ids(self.store.history(["A"], player="rowan")), ["4", "1"])
        self.assertEqual(ids(self.store.history(["A"], types=["tame"], since=50, until=150)), ["1"])
        self.assertEqual(ids(self.store.history(["A", "B"], types=["tame"])), ["5", "1"])
        self.assertEqual(ids(self.store.history(["A"], before=(200, "2"), limit=5)), ["1"])

    def test_csv_neutralises_spreadsheet_formulas(self):
        rows = [{"id": "x", "instance": "A", "t": 0, "type": "tribe_log", "tribe": "=cmd()", "text": "hi"}]
        text = history_csv(rows, {"A": "Island"}).decode("utf-8-sig")
        self.assertIn("'=cmd()", text)
        self.assertIn("Island", text)

    def test_cluster_override_beats_detected_cluster_and_can_be_cleared(self):
        status = {"A": {"cluster": "hog", "map": "Dragontopia_WP", "recv": 1e12}, "B": {"cluster": "hog"}}
        view = servers_view(self.store, status, {})
        self.assertEqual([s["cluster"] for s in view["servers"]], ["hog", "hog"])
        cfg = clean_servers({"clusters": {"B": ""}, "names": {"A": "Main"}, "kiosk": "A"}, {}, {"A", "B"})
        self.store.setting_set("servers", cfg)
        view = servers_view(self.store, status, {})
        self.assertEqual([(s["name"], s["cluster"]) for s in view["servers"]], [("Main", "hog"), ("B", "")])
        cfg = clean_servers({"clusters": {"B": None}}, cfg, {"A", "B"})
        self.assertNotIn("B", cfg["clusters"])
        with self.assertRaises(ValueError):
            clean_servers({"kiosk": "nope"}, cfg, {"A", "B"})

    def test_tab_visibility_keeps_overview(self):
        tabs = clean_tabs({"public": {"history": False, "overview": False, "admin": True}})
        self.assertFalse(tabs["public"]["history"])
        self.assertTrue(tabs["public"]["overview"])
        self.assertTrue(tabs["lan"]["history"])
        self.assertNotIn("admin", tabs["public"])


class AgentStatusTests(unittest.TestCase):
    def test_redacts_passwords_from_console_lines(self):
        line = "Commandline: Map?ServerPassword=hunter2?ServerAdminPassword=s3cret?Port=7780 -mods=1"
        out = agent.redact(line)
        self.assertNotIn("hunter2", out)
        self.assertNotIn("s3cret", out)
        self.assertIn("Port=7780", out)

    def test_lists_installed_and_enabled_mods(self):
        root = tempfile.mkdtemp()
        try:
            mods = os.path.join(root, "ShooterGame", "Binaries", "Win64", "ShooterGame", "Mods", "83374")
            os.makedirs(os.path.join(mods, "947033_9416180", "AwesomeSpyglass"))
            os.makedirs(os.path.join(mods, "947033_9000000", "AwesomeSpyglass"))
            os.makedirs(os.path.join(mods, "111_222", "Unused"))
            cfg = {"ark_root": root}
            found = agent.installed_mods(cfg, "x -mods=947033,935408 -log", {})
            self.assertEqual([(m["id"], m["file"], m["name"], m["active"]) for m in found],
                             [("935408", None, None, True), ("947033", "9416180", "AwesomeSpyglass", True),
                              ("111", "222", "Unused", False)])
        finally:
            shutil.rmtree(root, ignore_errors=True)


class MapImageTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.imgs = MapImages(self.dir, {"A_WP": {"image": "A_WP.png", "wiki": "A map.jpg"},
                                         "B_WP": {"image": "B_WP.png"}})
        self.calls = []

    def test_downloads_once_and_only_known_images(self):
        def fake(image, wiki):
            self.calls.append(wiki)
            open(os.path.join(self.dir, image), "wb").write(b"\xff\xd8\xffpicture")
        self.imgs.download = fake
        self.assertEqual(self.imgs.get("A_WP.png"), b"\xff\xd8\xffpicture")
        self.assertEqual(self.imgs.get("A_WP.png"), b"\xff\xd8\xffpicture")
        self.assertEqual(self.calls, ["A map.jpg"])
        self.assertIsNone(self.imgs.get("B_WP.png"))
        self.assertIsNone(self.imgs.get("../server.json"))

    def test_failed_download_is_not_retried_at_once(self):
        def fail(image, wiki):
            self.calls.append(wiki)
            raise OSError("offline")
        self.imgs.download = fail
        self.assertIsNone(self.imgs.get("A_WP.png"))
        self.assertIsNone(self.imgs.get("A_WP.png"))
        self.assertEqual(len(self.calls), 1)


class TribeLinkTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.dir, "stats.db"))
        self.links = TribeLinks(self.store)

    def tearDown(self):
        self.store.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_link_is_kept_until_renewed_or_turned_off(self):
        first = self.links.link("Hogs")["token"]
        self.assertEqual(self.links.link("Hogs")["token"], first)
        self.assertEqual(self.links.find(first), "Hogs")
        second = self.links.link("Hogs", new=True)["token"]
        self.assertIsNone(self.links.find(first))
        self.assertEqual(self.links.find(second), "Hogs")
        self.links.revoke("Hogs")
        self.assertIsNone(self.links.find(second))
        self.assertIsNone(self.links.find(""))

    def test_counts_views_and_unique_devices(self):
        self.links.link("Hogs")
        for ip in ("10.0.0.1", "10.0.0.1", "10.0.0.2"):
            self.links.count("Hogs", ip, "Firefox")
        st = self.links.stats("Hogs")
        self.assertEqual((st["views"], st["visitors"], st["week"]), (3, 2, 3))

    def test_tribe_view_hides_other_tribes_and_server_info(self):
        res = {"tribes": [{"name": "Hogs"}, {"name": "Solo"}],
               "players": [{"name": "Rowan", "tribe": "Hogs"}, {"name": "Kai", "tribe": "Solo"}],
               "player_details": {"Rowan": {}, "Kai": {}},
               "overview": {"online": ["Rowan", "Kai"], "fps": 30, "dinos_now": 9000},
               "live": {"players": [{"name": "Rowan", "tribe": "Hogs"}, {"name": "Kai", "tribe": "Solo"}]},
               "world": {"map": "X", "players": [{"name": "Kai", "tribe": "Solo"}],
                         "dinos": [{"tribe": "Hogs"}, {"tribe": "Solo"}], "live": None},
               "feed": [{"type": "tame", "player": "Rowan"}, {"type": "craft", "player": "Rowan"}],
               "crafted": {"Spear": 1}, "species": {"Rex": {}}}
        out = tribe_view(self.store, "A", res, "Hogs", {"Rowan"}, {"overview", "map", "dinos"})
        self.assertEqual([t["name"] for t in out["tribes"]], ["Hogs"])
        self.assertEqual([p["name"] for p in out["players"]], ["Rowan"])
        self.assertEqual(out["overview"]["online"], ["Rowan"])
        self.assertIsNone(out["overview"]["fps"])
        self.assertEqual([p["name"] for p in out["live"]["players"]], ["Rowan"])
        self.assertEqual(out["world"]["players"], [])
        self.assertEqual(out["world"]["dinos"], [{"tribe": "Hogs"}])
        self.assertEqual([e["type"] for e in out["feed"]], ["tame"])
        self.assertEqual(out["crafted"], {})
        tabs = tabs_for(["overview", "map"])
        self.assertTrue(tabs["map"])
        self.assertFalse(tabs["server"] or tabs["history"] or tabs["resources"])


if __name__ == "__main__":
    unittest.main()
