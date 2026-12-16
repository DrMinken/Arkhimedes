import contextlib
import shutil
import tempfile
import unittest
from pathlib import Path

from arkhimedes.agent import read_roster
from arkhimedes.server import (GEO_SCALE, MAPS, RESOURCE_MERGE_RADIUS, Store, clean_kiosk, clean_live, map_cal, map_data,
                               resource_category)


@contextlib.contextmanager
def tmpdir():
    path = tempfile.mkdtemp()
    try:
        yield path
    finally:
        # Windows cannot delete a SQLite file that is still open.
        shutil.rmtree(path, ignore_errors=True)


class ResourceMapTests(unittest.TestCase):
    def test_dragontopia_harvest_and_player_match_in_game_gps_and_image(self):
        cal = map_cal("Dragontopia_WP", MAPS)
        span = cal["max"] - cal["min"]
        readings = (
            (-1472032, 1091020, 78.70, 11.26, 0.03),
            (-1486862, 1121841, 79.52, 10.87, 0.005),
        )
        for x, y, lat, lon, tolerance in readings:
            with self.subTest(lat=lat, lon=lon):
                for world, expected, origin, div, lo in ((y, lat, "lat0", "latdiv", "ymin"), (x, lon, "lon0", "londiv", "min")):
                    gps = (world - cal[origin]) / cal[div]
                    self.assertAlmostEqual(gps, expected, delta=tolerance)
                    self.assertAlmostEqual(100 * (world - cal[lo]) / span, gps)

    def test_plugin_geo_calibrates_unknown_maps_and_config_overrides_it(self):
        live = clean_live({"t": 100, "players": [], "map": "SomeMod_WP",
                           "geo": {"lat_origin": -300000, "lat_scale": 6000 / GEO_SCALE,
                                   "lon_origin": -500000, "lon_scale": 6000 / GEO_SCALE}})
        live["recv"] = 0
        with tmpdir() as tmp:
            world = map_data(Store(str(Path(tmp) / "stats.db")), "I", set(), MAPS, live=live)
        cal = world["cal"]
        self.assertEqual((world["map"], cal["title"]), ("SomeMod_WP", "SomeMod"))
        self.assertEqual((cal["min"], cal["ymin"], cal["max"]), (-500000, -300000, 100000))
        self.assertAlmostEqual((0 - cal["lat0"]) / cal["latdiv"], 50)
        override = {"SomeMod_WP": {"gps": 5000}}
        self.assertEqual(map_cal("SomeMod_WP", MAPS, live["geo"], override)["latdiv"], 5000)
        self.assertNotIn("geo", clean_live({"map": "X", "geo": {"lat_origin": 1, "lat_scale": 0,
                                                                "lon_origin": 1, "lon_scale": 1}}))

    def test_resource_categories_exclude_stone_and_tree_harvests(self):
        self.assertEqual(resource_category("Raw Metal"), "Metal")
        self.assertEqual(resource_category("Silica Pearls"), "Silica Pearls")
        self.assertEqual(resource_category("Element Shard"), "Element Shards")
        self.assertEqual(resource_category("Stone"), None)
        self.assertEqual(resource_category("Wood"), None)
        self.assertEqual(resource_category("Thatch"), None)
        self.assertEqual(resource_category("Unclassified Resource"), "Other")

    def test_harvest_locations_merge_across_types_and_ignore_duplicate_events(self):
        with tmpdir() as tmp:
            store = Store(str(Path(tmp) / "stats.db"))
            events = [
                {"id": "metal-1", "t": 1, "type": "resource", "map": "Dragontopia_WP",
                 "item": "Raw Metal", "x": 0, "y": 0},
                {"id": "pearls-1", "t": 2, "type": "resource", "map": "Dragontopia_WP", "item": "Silica Pearls",
                 "x": RESOURCE_MERGE_RADIUS, "y": 0},
                {"id": "stone-1", "t": 3, "type": "resource", "map": "Dragontopia_WP",
                 "item": "Stone", "x": 200, "y": 0},
                {"id": "wood-1", "t": 4, "type": "resource", "map": "Dragontopia_WP",
                 "item": "Wood", "x": 20, "y": 0},
                {"id": "oil-1", "t": 5, "type": "resource", "map": "Dragontopia_WP",
                 "item": "Oil", "x": RESOURCE_MERGE_RADIUS + 5000, "y": 0},
            ]

            store.ingest("Hog3", events, None)
            store.ingest("Hog3", [events[1]], None)

            markers = store.resources("Hog3")
            self.assertEqual(len(markers), 2)
            merged = next(marker for marker in markers if marker["hits"] == 2)
            self.assertEqual(merged["resources"], {"Metal": {"hits": 1}, "Silica Pearls": {"hits": 1}})
            self.assertEqual(sum(marker["hits"] for marker in markers), 3)

            store.ingest("Bounds", [
                {"id": "edge-1", "t": 1, "type": "resource", "map": "Dragontopia_WP",
                 "item": "Metal", "x": 0, "y": 0},
                {"id": "edge-2", "t": 2, "type": "resource", "map": "Dragontopia_WP", "item": "Oil",
                 "x": RESOURCE_MERGE_RADIUS + 1, "y": 0},
            ], None)
            self.assertEqual(len(store.resources("Bounds")), 2)

            store.ingest("Hog3", [
                {"id": "pos-1", "t": 10, "type": "pos", "map": "Dragontopia_WP",
                 "players": [], "dinos": []},
            ], None)
            world = map_data(store, "Hog3", set(), MAPS)
            self.assertEqual(len(world["resources"]), 2)
            store.db.close()

    def test_live_weather_and_player_temperature_are_sanitized(self):
        live = clean_live({"players": [{"name": "A", "x": 1, "y": 2, "temp": 23.46, "rain": True},
                                       {"name": "B", "x": 1, "y": 2, "temp": float("nan"), "rain": "yes"}],
                           "weather": {"raining": 1, "rain": 0.7, "fog": float("nan"), "hot": True, "base_temp": 5000}})
        self.assertEqual(live["players"][0]["temp"], 23.5)
        self.assertIs(live["players"][0]["rain"], True)
        self.assertNotIn("temp", live["players"][1])
        self.assertNotIn("rain", live["players"][1])
        self.assertEqual(live["weather"], {"raining": True, "snowing": False, "rain": 0.7})
        self.assertNotIn("weather", clean_live({"players": []}))

    def test_wild_taming_telemetry_is_sanitized(self):
        live = clean_live({"players": [], "taming": [
            {"id": 11, "species": "Rex", "tribe": "Hogs", "player": "Rowan", "level": 90,
             "torpor": 500.126, "max_torpor": 1000, "progress": 0.4, "eta_seconds": 3600,
             "effectiveness": 99, "secret": "drop"},
            {"id": 12, "species": "Bad", "tribe": "Hogs", "level": True, "progress": float("nan"),
             "torpor": -1, "eta_seconds": 9999999},
            "junk",
        ]})
        self.assertEqual(live["taming"], [
            {"id": 11, "species": "Rex", "tribe": "Hogs", "level": 90, "torpor": 500.13,
             "max_torpor": 1000.0, "progress": 0.4, "eta_seconds": 3600, "player": "Rowan"},
            {"id": 12, "species": "Bad", "tribe": "Hogs"},
        ])

    def test_player_detail_is_sanitized_and_kept_for_offline_profiles(self):
        live = clean_live({"players": [{"name": "A", "x": 1, "y": 2, "zone": "Canopy Forest West", "wind": 0.25,
                                        "detail": {"level": 72, "points": 1, "xp": 73001.74, "xp_next": float("inf"),
                                                   "stats": {"health": {"cur": 200, "max": 200, "pts": 10},
                                                             "melee": {"cur": float("nan"), "max": 0, "pts": 0},
                                                             "hacks": {"cur": 1}},
                                                   "gear": [{"name": "Hide Hat", "slot": 0, "quality": 0, "dur": 0.9},
                                                            {"slot": 1}, "junk"]}}]})
        p = live["players"][0]
        self.assertEqual((p["zone"], p["wind"]), ("Canopy Forest West", 0.25))
        d = p["detail"]
        self.assertEqual((d["level"], d["points"], d["xp"]), (72, 1, 73001.7))
        self.assertNotIn("xp_next", d)
        self.assertEqual(d["stats"], {"health": {"cur": 200, "max": 200, "pts": 10}, "melee": {"max": 0, "pts": 0}})
        self.assertEqual(d["gear"], [{"name": "Hide Hat", "slot": 0, "quality": 0, "dur": 0.9}])
        with tmpdir() as tmp:
            store = Store(str(Path(tmp) / "stats.db"))
            store.set_details("Hog3", [("A", 100, d)])
            store.set_details("Hog3", [("A", 200, dict(d, level=73))])
            self.assertEqual(store.details("Hog3")["A"]["level"], 73)
            self.assertEqual(store.details("Hog3")["A"]["t"], 200)
            self.assertEqual(store.details("Other"), {})

    def test_kiosk_settings_merge_validate_and_persist(self):
        with self.assertRaises(ValueError):
            clean_kiosk([])
        with tmpdir() as tmp:
            path = str(Path(tmp) / "stats.db")
            store = Store(path)
            self.assertTrue(store.kiosk()["news"]["hunt"])
            self.assertFalse(store.kiosk()["news"]["leave"])
            store.kiosk_set({"news": {"hunt": False, "bogus": False, "tame": "no"}, "ticker": {"craft": False},
                             "facts": False, "story_secs": 999})
            store.kiosk_set({"autozoom": False})
            k = Store(path).kiosk()
        self.assertFalse(k["news"]["hunt"])
        self.assertTrue(k["news"]["tame"])
        self.assertNotIn("bogus", k["news"])
        self.assertFalse(k["ticker"]["craft"])
        self.assertFalse(k["facts"])
        self.assertFalse(k["autozoom"])
        self.assertEqual(k["story_secs"], 9)

    def test_roster_survives_unreadable_save_files_after_game_update(self):
        with tmpdir() as tmp:
            # a truncated/changed-format file and a non-numeric tribe file name
            Path(tmp, "123.arktribe").write_bytes(b"\x05\x00\x00\x00Tribe")
            Path(tmp, "broken.arktribe").write_bytes(b"\xff" * 64)
            Path(tmp, "1.arkprofile").write_bytes(b"\x00" * 16)
            roster = read_roster(tmp)
        self.assertIsInstance(roster["tribes"], list)
        self.assertEqual(roster["players"], [])


if __name__ == "__main__":
    unittest.main()
