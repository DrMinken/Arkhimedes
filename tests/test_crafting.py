import contextlib
import tempfile
import time
import unittest
from pathlib import Path

from arkhimedes.server import Store, summary


class CraftingTests(unittest.TestCase):
    def test_stack_sizes_are_excluded_and_unattributed_crafts_do_not_credit_players(self):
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
            store = Store(str(Path(tmp) / "stats.db"))
            stack.enter_context(contextlib.closing(store.db))
            for event in events:
                event["t"] = now
            store.ingest("Hog3", events[:4], None)
            before = summary(store, "Hog3")
            self.assertTrue(before["legacy_crafts"])
            self.assertFalse(before["crafting_source"])
            self.assertEqual(before["daily"]["crafts"], 0)

            store.ingest("Hog3", events[4:], None)
            report = summary(store, "Hog3")
            self.assertTrue(report["crafting_source"])
            self.assertEqual(report["crafted"], {"A": [("Gunpowder", 2)]})
            self.assertEqual(report["unattributed_crafts"], [("Metal Ingot", 3)])
            self.assertEqual(report["daily"]["crafts"], 5)
            self.assertEqual([(p["name"], p["crafted"]) for p in report["players"]], [("A", 2)])
            self.assertEqual({e["id"] for e in report["feed"] if e["type"] == "craft"}, {"new-player", "new-forge"})
            self.assertEqual(len(store.events("Hog3", ["craft"])), 5)
