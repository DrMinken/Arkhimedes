import contextlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from arkhimedes.server import Store, summary


class CraftingTests(unittest.TestCase):
    def test_stored_stack_sizes_become_single_crafts_and_unattributed_crafts_do_not_credit_players(self):
        now = int(time.time())
        events = [
            {"id": "join", "type": "join", "name": "A"},
            {"id": "old-forge-1", "type": "craft", "player": "Unknown", "item": "Metal Ingot", "qty": 88},
            {"id": "old-forge-2", "type": "craft", "player": "Unknown", "item": "Metal Ingot", "qty": 89},
            {"id": "old-player", "type": "craft", "player": "A", "item": "Gunpowder", "qty": 90},
            {"id": "new-player", "type": "craft", "player": "A", "item": "Gunpowder", "qty": 2,
             "unit": "completion"},
            {"id": "new-forge", "type": "craft", "player": "", "tribe": "A", "station": "Refining Forge",
             "item": "Metal Ingot", "qty": 3, "unit": "completion"},
        ]
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            path = str(Path(tmp) / "stats.db")
            for event in events:
                event["t"] = now
            with contextlib.closing(Store(path).db) as db, db:  # rows stored by an older release
                db.executemany("INSERT INTO events VALUES(?,?,?,?,?)",
                               [(e["id"], "Hog3", now, e["type"], json.dumps(e)) for e in events[1:3]])
            store = Store(path)
            stack.enter_context(contextlib.closing(store.db))
            store.ingest("Hog3", events[:1] + events[3:4], None)  # an outdated plugin's stack size is refused
            before = summary(store, "Hog3")
            self.assertEqual(before["unattributed_crafts"], [("Metal Ingot", 2)])
            self.assertEqual(before["daily"]["crafts"], 2)
            self.assertEqual({e["id"] for e in store.events("Hog3", ["craft"])}, {"old-forge-1", "old-forge-2"})

            store.ingest("Hog3", events[4:], None)
            report = summary(store, "Hog3")
            self.assertTrue(report["crafting_source"])
            self.assertEqual(report["crafted"], {"A": [("Gunpowder", 2)]})
            self.assertEqual(report["unattributed_crafts"], [("Metal Ingot", 5)])
            self.assertEqual(report["daily"]["crafts"], 7)
            self.assertEqual([(p["name"], p["crafted"]) for p in report["players"]], [("A", 2)])
            self.assertEqual({e["id"] for e in report["feed"] if e["type"] == "craft"},
                             {"old-forge-1", "old-forge-2", "new-player", "new-forge"})
            self.assertEqual(len(store.events("Hog3", ["craft"])), 4)


class PerformanceSpikeTests(unittest.TestCase):
    def test_only_counts_frame_stalls_over_one_second(self):
        now = int(time.time())
        events = [
            {"id": "brief", "t": now, "type": "perf", "gtmax": 250, "fps": 30, "gt": 20,
             "players": 1, "npc": 0, "structures": 0},
            {"id": "one-second", "t": now + 1, "type": "perf", "gtmax": 1000, "fps": 30, "gt": 20,
             "players": 1, "npc": 0, "structures": 0},
            {"id": "severe", "t": now + 2, "type": "perf", "gtmax": 1001, "fps": 30, "gt": 20,
             "players": 1, "npc": 0, "structures": 0},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "stats.db"))
            self.addCleanup(store.db.close)
            store.ingest("Hog3", events, None)
            report = summary(store, "Hog3", maps={})
        self.assertEqual(report["overview"]["spikes"], 1)
        self.assertEqual(report["overview"]["spike_threshold_ms"], 1000)


class CleanDetailBodyTest(unittest.TestCase):
    def test_keeps_valid_body_and_colours(self):
        from arkhimedes.server import clean_detail
        out = clean_detail({"female": True, "body": [0.5, -0.5] + [0] * 24,
                            "colors": [[0.4, 0.2, 0.1, 1], [0.05, 0.03, 0.02]]})
        self.assertTrue(out["female"])
        self.assertEqual(out["body"][:2], [0.5, -0.5])
        self.assertEqual(out["colors"], [[0.4, 0.2, 0.1], [0.05, 0.03, 0.02]])

    def test_rejects_bad_values(self):
        from arkhimedes.server import clean_detail
        out = clean_detail({"female": "yes", "body": [0, 5], "colors": [[-1, 0, 0], "red"]})
        self.assertNotIn("female", out)
        self.assertNotIn("body", out)
        self.assertEqual(out["colors"], [])


class WikiItemSkinTest(unittest.TestCase):
    def test_falls_back_to_skin_picture(self):
        from arkhimedes.server import Wiki
        with tempfile.TemporaryDirectory() as tmp:
            w = Wiki(tmp)
            w.info = lambda name: {"name": name, "ok": False, "t": 0}
            tried = []

            def get(url, limit=0):
                tried.append(url)
                if url.endswith("Ranger_Hood_Skin.png"):
                    return b"PNG", "image/png"
                raise OSError("404")
            w._get = get
            self.assertEqual(w.image("Ranger Hood", "item"), b"PNG")
            self.assertTrue(tried[0].endswith("Ranger_Hood.png"))

    def test_rate_limit_is_not_cached_as_missing(self):
        import os
        import urllib.error
        from arkhimedes.server import Wiki
        with tempfile.TemporaryDirectory() as tmp:
            w = Wiki(tmp)
            w.info = lambda name: {"name": name, "ok": False, "t": 0}

            def get(url, limit=0):
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            w._get = get
            self.assertIsNone(w.image("Ranger Boots", "item"))
            self.assertFalse(os.path.exists(os.path.join(tmp, "Ranger Boots.item.png")))
