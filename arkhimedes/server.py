"""Arkhimedes server: stores events from one or more agents and serves a read-only
stats page. Pages are only served to local network addresses; agents need the key."""
import collections
import gzip
import hmac
import ipaddress
import json
import math
import os
import re
import sqlite3
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, patch_notes

HERE = os.path.dirname(os.path.abspath(__file__))
KEY_MAX_FAILS, KEY_LOCKOUT = 10, 600  # wrong admin keys per address before a 10 minute lockout
DEFAULT_ALLOW = ["127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
DATA_HOME = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "arkhimedes")
MAP_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_ .-]{0,63}$")


def norm_cal(c):
    """Map calibration -> {min, max, ymin, lat0, latdiv, lon0, londiv}: the image covers world x min..max and
    y ymin..ymin+(max-min); GPS lat = (y - lat0) / latdiv, lon = (x - lon0) / londiv.
    Accepts the short form {"gps": N} for maps centred on GPS 50/50."""
    c = dict(c or {})
    if c.get("gps") and "lat0" not in c:
        g = float(c["gps"])
        c.update(lat0=-50 * g, lon0=-50 * g, latdiv=g, londiv=g)
    if not all(isinstance(c.get(k), (int, float)) for k in ("lat0", "latdiv", "lon0", "londiv")) \
            or c["latdiv"] <= 0 or c["londiv"] <= 0:
        return {k: c[k] for k in ("title", "image") if k in c} or None
    span = 100 * max(c["latdiv"], c["londiv"])
    c.setdefault("min", c["lon0"])
    c.setdefault("ymin", c["lat0"])
    c.setdefault("max", c["min"] + span)
    c.setdefault("gps", min(c["latdiv"], c["londiv"]))
    return c


def geo_cal(geo):
    """Calibration from the map's own APrimalWorldSettings (sent by the LivePositions plugin)."""
    if not geo:
        return None
    return {"lat0": geo["lat_origin"], "latdiv": geo["lat_scale"] * GEO_SCALE,
            "lon0": geo["lon_origin"], "londiv": geo["lon_scale"] * GEO_SCALE}


def _ip(text):
    ip = ipaddress.ip_address(text)
    return ip.ipv4_mapped or ip if ip.version == 6 else ip


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def load_maps(extra=None):
    with open(os.path.join(HERE, "maps.json"), encoding="utf-8") as fh:
        maps = {k: v for k, v in json.load(fh).items() if not k.startswith("_")}
    for name, c in (extra or {}).items():
        maps[name] = {**maps.get(name, {}), **c}
    return maps


CAL_KEYS = ("lat0", "latdiv", "lon0", "londiv", "gps", "min", "max", "ymin")
# world units per GPS degree = LatitudeScale * GEO_SCALE (verified on Dragontopia: 3800 * 10 = 38000)
GEO_SCALE = 10
MAPS = load_maps()
# starting points from community reports (lat, lon) - edit/extend on the map page
LIVE_FRESH = 20      # seconds a live update from the LivePositions plugin counts as current
LIVE_TRAIL_EVERY = 30
PERF_STALE_SECONDS = 600
HEAT_CELL = 10000    # heat map cell size in world units
HEAT_FLUSH = 60      # seconds between heat map writes
RESOURCE_MERGE_RADIUS = 2500  # 25 m in Unreal world units
RESOURCE_TYPES = ("Metal", "Crystal", "Obsidian", "Oil", "Sulfur", "Silica Pearls",
                  "Black Pearls", "Element", "Element Shards", "Other")
WIKI = "https://ark.wiki.gg"
WIKI_UA = "Arkhimedes/1.0 (self-hosted ARK server stats page; caches images)"
SPECIES_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '().-]{0,47}$")
_REP = "community report - check in game"
SEED_PINS = [("Dragontopia_WP", "Metal", 50.3, 50.2, _REP), ("Dragontopia_WP", "Metal", 57.4, 44.8, _REP),
             ("Dragontopia_WP", "Crystal", 61.5, 47.5, _REP), ("Dragontopia_WP", "Obsidian", 61.0, 47.0, _REP),
             ("Dragontopia_WP", "Oil", 33.0, 87.2, _REP), ("Dragontopia_WP", "Silica Pearls", 33.0, 87.2, _REP)]


def resource_category(item):
    if not isinstance(item, str) or not item.strip():
        return None
    name = re.sub(r"\s+", " ", item.casefold()).strip()
    words = set(re.findall(r"[a-z]+", name))
    if words.intersection({"stone", "wood", "thatch"}):
        return None
    if "obsidian" in name:
        return "Obsidian"
    if "black pearl" in name:
        return "Black Pearls"
    if "silica pearl" in name:
        return "Silica Pearls"
    if "element shard" in name:
        return "Element Shards"
    if "element" in words:
        return "Element"
    for word, category in (("metal", "Metal"), ("crystal", "Crystal"), ("oil", "Oil"), ("sulfur", "Sulfur")):
        if word in words:
            return category
    return "Other"

class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, instance TEXT, t INTEGER, type TEXT, data TEXT);
                CREATE INDEX IF NOT EXISTS ev_it ON events(instance, type, t);
                CREATE TABLE IF NOT EXISTS roster(instance TEXT PRIMARY KEY, t INTEGER, data TEXT);
                CREATE TABLE IF NOT EXISTS pins(id INTEGER PRIMARY KEY, map TEXT, layer TEXT, lat REAL, lon REAL, note TEXT);
                CREATE TABLE IF NOT EXISTS heat(instance TEXT, day INTEGER, player TEXT, cx INTEGER, cy INTEGER, secs REAL,
                                                PRIMARY KEY(instance, day, player, cx, cy));
                CREATE TABLE IF NOT EXISTS resource_markers(id INTEGER PRIMARY KEY, instance TEXT NOT NULL, map TEXT NOT NULL,
                    x REAL NOT NULL, y REAL NOT NULL, samples INTEGER NOT NULL, last_seen INTEGER NOT NULL, types TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS resource_instance_map_xy ON resource_markers(instance, map, x, y);
                CREATE TABLE IF NOT EXISTS player_details(instance TEXT, name TEXT, t INTEGER, data TEXT,
                                                          PRIMARY KEY(instance, name));
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, data TEXT);
            """)
            if not self.db.execute("SELECT 1 FROM heat LIMIT 1").fetchone():
                self._heat_backfill()
            if not self.db.execute("SELECT 1 FROM pins LIMIT 1").fetchone():
                self.db.executemany("INSERT INTO pins(map,layer,lat,lon,note) VALUES(?,?,?,?,?)", SEED_PINS)
                self.db.commit()
            # Plugins before 1.2.0 stored the resulting stack size as qty, one record per completed craft.
            self.db.execute("""UPDATE events SET data = json_set(data, '$.qty', 1, '$.unit', 'completion',
                '$.player', CASE json_extract(data, '$.player') WHEN 'Unknown' THEN ''
                                 ELSE COALESCE(json_extract(data, '$.player'), '') END)
                WHERE type='craft' AND json_extract(data, '$.unit') IS NOT 'completion'""")
            self.db.commit()

    def _heat_backfill(self):
        """Seed the heat map from the 30 s live samples stored before the heat table existed."""
        acc = collections.Counter()
        for inst, data in self.db.execute("SELECT instance, data FROM events WHERE type='live'"):
            e = json.loads(data)
            for p in e.get("players", []):
                acc[(inst, e["t"] // 86400, p["name"], int(p["x"] // HEAT_CELL), int(p["y"] // HEAT_CELL))] += LIVE_TRAIL_EVERY
        if acc:
            self._heat_write(acc)

    def _heat_write(self, acc):
        with self.db:
            self.db.executemany("INSERT INTO heat VALUES(?,?,?,?,?,?) ON CONFLICT(instance,day,player,cx,cy) "
                                "DO UPDATE SET secs=secs+excluded.secs", [(*k, v) for k, v in acc.items()])

    def heat_add(self, acc):
        with self.lock:
            self._heat_write(acc)

    def heat(self, instance, days, player):
        q, args = "SELECT cx, cy, SUM(secs) FROM heat WHERE instance=?", [instance]
        if days:
            q += " AND day>=?"
            args.append(int(time.time()) // 86400 - days + 1)
        if player:
            q += " AND player=?"
            args.append(player)
        with self.lock:
            cells = [[r[0], r[1], round(r[2])] for r in self.db.execute(q + " GROUP BY cx, cy", args)]
            names = [r[0] for r in self.db.execute("SELECT DISTINCT player FROM heat WHERE instance=? ORDER BY player",
                                                   (instance,))]
        return {"cell": HEAT_CELL, "cells": cells, "players": names}

    def kiosk(self):
        with self.lock:
            row = self.db.execute("SELECT data FROM settings WHERE key='kiosk'").fetchone()
        try:
            return clean_kiosk(json.loads(row[0]) if row else {})
        except ValueError:
            return clean_kiosk({})

    def kiosk_set(self, data):
        new = clean_kiosk(data, self.kiosk())
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES('kiosk', ?)", (json.dumps(new),))
        return new

    def pins(self, mapname):
        with self.lock:
            return [{"id": r[0], "layer": r[1], "lat": r[2], "lon": r[3], "note": r[4]} for r in
                    self.db.execute("SELECT id,layer,lat,lon,note FROM pins WHERE map=? ORDER BY layer,id", (mapname,))]

    def resources(self, instance, map_name=None):
        with self.lock:
            query = "SELECT id,x,y,samples,last_seen,types FROM resource_markers WHERE instance=?"
            args = [instance]
            if map_name:
                query += " AND map=?"
                args.append(map_name)
            rows = self.db.execute(query + " ORDER BY last_seen DESC", args).fetchall()
        return [{"id": r[0], "x": r[1], "y": r[2], "hits": r[3], "last_seen": r[4],
                 "resources": json.loads(r[5])} for r in rows]

    def _add_resource_marker(self, instance, event):
        category = resource_category(event.get("item"))
        if category is None:
            return
        map_name = str(event.get("map") or "unknown")[:64]
        try:
            x, y, timestamp = float(event["x"]), float(event["y"]), int(event["t"])
        except (KeyError, TypeError, ValueError, OverflowError):
            return
        if not math.isfinite(x) or not math.isfinite(y) or abs(x) > 2_000_000 or abs(y) > 2_000_000:
            return

        radius = RESOURCE_MERGE_RADIUS
        candidates = self.db.execute(
            "SELECT id,x,y,samples,last_seen,types FROM resource_markers "
            "WHERE instance=? AND map=? AND x BETWEEN ? AND ? AND y BETWEEN ? AND ?",
            (instance, map_name, x - radius, x + radius, y - radius, y + radius)).fetchall()
        nearest = None
        nearest_distance = radius * radius
        for marker in candidates:
            distance = (marker[1] - x) ** 2 + (marker[2] - y) ** 2
            if distance <= nearest_distance:
                nearest, nearest_distance = marker, distance

        if nearest is None:
            types = {category: {"hits": 1}}
            self.db.execute("INSERT INTO resource_markers(instance,map,x,y,samples,last_seen,types) "
                            "VALUES(?,?,?,?,?,?,?)", (instance, map_name, x, y, 1, timestamp, json.dumps(types)))
            return

        marker_id, old_x, old_y, samples, last_seen, raw_types = nearest
        types = json.loads(raw_types)
        types.setdefault(category, {"hits": 0})["hits"] += 1
        next_samples = samples + 1
        center_x = (old_x * samples + x) / next_samples
        center_y = (old_y * samples + y) / next_samples
        self.db.execute("UPDATE resource_markers SET x=?,y=?,samples=?,last_seen=?,types=? WHERE id=?",
                        (center_x, center_y, next_samples, max(last_seen, timestamp), json.dumps(types), marker_id))

    def pin_edit(self, d):
        with self.lock, self.db:
            if d.get("op") == "add":
                lat, lon = float(d["lat"]), float(d["lon"])
                layer = str(d["layer"]).strip()[:40]
                if not layer or not (-10 <= lat <= 110 and -10 <= lon <= 110):
                    raise ValueError("bad pin")
                return self.db.execute("INSERT INTO pins(map,layer,lat,lon,note) VALUES(?,?,?,?,?)",
                                       (str(d["map"])[:64], layer, round(lat, 2), round(lon, 2),
                                        str(d.get("note") or "")[:120])).lastrowid
            if d.get("op") == "del":
                return self.db.execute("DELETE FROM pins WHERE id=?", (int(d["id"]),)).rowcount
        raise ValueError("unknown op")

    def ingest(self, instance, events, roster):
        rows = [(e["id"], instance, int(e["t"]), e["type"], json.dumps(e)) for e in events
                if isinstance(e, dict) and e.get("id") and e.get("type") and "t" in e
                and (e["type"] != "craft" or e.get("unit") == "completion")]
        with self.lock, self.db:
            fresh_resources = []
            seen = set()
            for e in events:
                if not isinstance(e, dict) or e.get("type") != "resource" or not e.get("id") or e["id"] in seen:
                    continue
                seen.add(e["id"])
                if not self.db.execute("SELECT 1 FROM events WHERE id=?", (e["id"],)).fetchone():
                    fresh_resources.append(e)
            cur = self.db.executemany("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?)", rows)
            for event in fresh_resources:
                self._add_resource_marker(instance, event)
            if roster is not None:
                self.db.execute("INSERT OR REPLACE INTO roster VALUES(?,?,?)",
                                (instance, int(time.time()), json.dumps(roster)))
        return cur.rowcount

    def set_details(self, instance, rows):
        with self.lock:
            self.db.executemany("INSERT OR REPLACE INTO player_details(instance,name,t,data) VALUES(?,?,?,?)",
                                [(instance, name, t, json.dumps(d)) for name, t, d in rows])
            self.db.commit()

    def details(self, instance):
        with self.lock:
            return {name: dict(json.loads(data), t=t) for name, t, data in
                    self.db.execute("SELECT name,t,data FROM player_details WHERE instance=?", (instance,))}

    def instances(self):
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT DISTINCT instance FROM events ORDER BY instance")]

    def events(self, instance, types, since=0):
        q = "SELECT data FROM events WHERE instance=? AND t>=? AND type IN (%s) ORDER BY t" % ",".join("?" * len(types))
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute(q, (instance, since, *types))]

    def roster(self, instance):
        with self.lock:
            r = self.db.execute("SELECT t, data FROM roster WHERE instance=?", (instance,)).fetchone()
        return (r[0], json.loads(r[1])) if r else (None, {"tribes": [], "players": []})

    def latest(self, instance, etype):
        with self.lock:
            r = self.db.execute("SELECT data FROM events WHERE instance=? AND type=? ORDER BY t DESC LIMIT 1",
                                (instance, etype)).fetchone()
        return json.loads(r[0]) if r else None


class Wiki:
    """Species info and pictures from the ARK wiki, fetched by the server once and cached on disk,
    so browsers on the LAN never talk to the internet themselves."""

    def __init__(self, folder):
        self.dir = folder
        os.makedirs(folder, exist_ok=True)
        self.lock = threading.Lock()

    def _get(self, url, limit=4_000_000):
        req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.read(limit), r.headers.get("Content-Type", "")

    def info(self, name):
        fp = os.path.join(self.dir, name + ".json")
        try:
            d = json.load(open(fp, encoding="utf-8"))
            if d.get("ok") or time.time() - d.get("t", 0) < 86400:
                return d
        except (OSError, ValueError):
            pass
        d = {"name": name, "ok": False, "t": int(time.time())}
        try:
            q = urllib.parse.urlencode({"action": "query", "format": "json", "prop": "pageprops", "redirects": 1,
                                        "titles": name})
            pages = json.loads(self._get(WIKI + "/api.php?" + q)[0])["query"]["pages"]
            pg = next(iter(pages.values()))
            if "missing" not in pg:
                pp = pg.get("pageprops", {})
                d.update(ok=True, title=pg["title"], url=WIKI + "/wiki/" + urllib.parse.quote(pg["title"].replace(" ", "_")),
                         description=re.sub(r"^\s*\u201c.*?\u201e[^\n]*\n", "", pp.get("description", ""), flags=re.S).strip()[:600], thumb=pp.get("thumb", ""))
        except (OSError, ValueError, KeyError, StopIteration):
            d["error"] = True
        if d["ok"] or not d.get("error"):
            with open(fp + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            os.replace(fp + ".tmp", fp)
        return d

    def image(self, name, kind):
        fp = os.path.join(self.dir, "%s.%s.png" % (name, kind))
        if os.path.isfile(fp) and (os.path.getsize(fp) or time.time() - os.path.getmtime(fp) < 86400):
            return open(fp, "rb").read() or None
        info = self.info(name)
        files = ([name + ".png", info.get("title", name) + ".png"] + ([name + " Skin.png"] if kind == "item" else [])
                 if kind in ("icon", "item") else
                 [info.get("thumb"), "Dossier_%s.png" % info.get("title", name), "ASA_%s_Doss.png" % info.get("title", name)])
        data, failed = b"", False
        for f in filter(None, files):
            try:
                body, ctype = self._get(WIKI + "/wiki/Special:FilePath/" + urllib.parse.quote(f.replace(" ", "_")) +
                                        ("?width=480" if kind == "dossier" else ""))
                if ctype.startswith("image/"):
                    data = body
                    break
            except urllib.error.HTTPError as e:
                failed |= e.code != 404  # rate limits and outages are retried, not cached as "no picture"
            except OSError:
                failed = True
        if data or not failed and (info.get("ok") or not info.get("error")):
            with open(fp, "wb") as fh:  # empty file = no picture on the wiki
                fh.write(data)
        return data or None


def _num(v, lo=-1e9, hi=1e9):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi


STAT_KEYS = ("health", "stamina", "torpidity", "oxygen", "food", "water", "weight", "melee", "speed",
             "fortitude", "crafting")


def clean_detail(d):
    """Level, stats and gear from the plugin's per-player detail block."""
    if not isinstance(d, dict):
        return None
    out = {k: int(d[k]) for k in ("level", "points") if _num(d.get(k), 0, 100000)}
    out.update({k: round(float(d[k]), 1) for k in ("xp", "xp_next") if _num(d.get(k), 0, 1e12)})
    if isinstance(d.get("female"), bool):
        out["female"] = d["female"]
    body = d.get("body")
    if isinstance(body, list) and all(_num(v, -1, 1) for v in body[:26]):
        out["body"] = [round(float(v), 3) for v in body[:26]]
    colors = d.get("colors")
    if isinstance(colors, list):
        out["colors"] = [[round(float(c), 3) for c in rgb[:3]] for rgb in colors[:4]
                         if isinstance(rgb, list) and len(rgb) >= 3 and all(_num(c, 0, 16) for c in rgb[:3])]
    stats = d.get("stats") if isinstance(d.get("stats"), dict) else {}
    out["stats"] = {k: {f: (int(v[f]) if f == "pts" else round(float(v[f]), 2)) for f in ("cur", "max", "pts")
                        if _num(v.get(f), -1e7, 1e7)}
                    for k, v in stats.items() if k in STAT_KEYS and isinstance(v, dict)}
    gear = []
    for g in (d.get("gear") or [])[:24] if isinstance(d.get("gear"), list) else []:
        if isinstance(g, dict) and g.get("name"):
            item = {"name": str(g["name"])[:64]}
            item.update({k: int(g[k]) for k in ("slot", "quality") if _num(g.get(k), 0, 255)})
            item.update({k: round(float(g[k]), 2) for k in ("rating", "dur") if _num(g.get(k), 0, 1e4)})
            gear.append(item)
    out["gear"] = gear
    return out


def clean_live(data):
    """Keep only what the map needs from a plugin update (names, tribe, position, mount)."""
    out = []
    for p in (data.get("players") or [])[:200]:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        q = {"name": str(p["name"])[:64], "tribe": str(p.get("tribe") or "")[:64]}
        if all(isinstance(p.get(k), (int, float)) for k in ("x", "y")):
            q.update(x=float(p["x"]), y=float(p["y"]), z=float(p.get("z") or 0))
            if isinstance(p.get("temp"), (int, float)) and math.isfinite(p["temp"]) and -100 < p["temp"] < 100:
                q["temp"] = round(float(p["temp"]), 1)
            if isinstance(p.get("rain"), bool):
                q["rain"] = p["rain"]
            if _num(p.get("wind"), 0, 1000):
                q["wind"] = round(float(p["wind"]), 2)
            if p.get("zone"):
                q["zone"] = str(p["zone"])[:64]
            if p.get("riding"):
                q["riding"] = str(p["riding"])[:64]
                q["riding_name"] = str(p.get("riding_name") or "")[:64]
        else:
            q["dead"] = True
        detail = clean_detail(p.get("detail"))
        if detail:
            q["detail"] = detail
        out.append(q)
    result = {"t": int(data.get("t") or time.time()), "interval": int(data.get("interval") or 2), "players": out}
    day_time = data.get("day_time")
    if isinstance(day_time, dict) and isinstance(day_time.get("hour"), int) and isinstance(day_time.get("minute"), int):
        if 0 <= day_time["hour"] < 24 and 0 <= day_time["minute"] < 60:
            result["day_time"] = {"day": str(day_time.get("day") or "")[:32],
                                  "hour": day_time["hour"], "minute": day_time["minute"]}
    if isinstance(data.get("map"), str) and MAP_NAME_RE.match(data["map"]):
        result["map"] = data["map"]
        geo = data.get("geo")
        if isinstance(geo, dict):
            vals = {k: geo.get(k) for k in ("lat_origin", "lat_scale", "lon_origin", "lon_scale")}
            if all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals.values()) \
                    and vals["lat_scale"] > 0 and vals["lon_scale"] > 0:
                result["geo"] = {k: float(v) for k, v in vals.items()}
    weather = data.get("weather")
    if isinstance(weather, dict):
        w = {k: bool(weather.get(k)) for k in ("raining", "snowing")}
        for k in ("rain", "snow", "fog", "hot", "cold", "base_temp"):
            v = weather.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 1000:
                w[k] = float(v)
        result["weather"] = w

    def breeding_list(key):
        items = []
        for dino in (data.get("breeding") or {}).get(key, [])[:300]:
            if not isinstance(dino, dict) or not dino.get("species"):
                continue
            item = {"name": str(dino.get("name") or dino["species"])[:64],
                    "species": str(dino["species"])[:64], "tribe": str(dino.get("tribe") or "")[:64]}
            progress = dino.get("progress")
            if isinstance(progress, (int, float)) and math.isfinite(progress) and 0 <= progress <= 1:
                item["progress"] = float(progress)
            if all(isinstance(dino.get(k), (int, float)) and math.isfinite(dino[k]) for k in ("x", "y")):
                item.update(x=float(dino["x"]), y=float(dino["y"]))
            items.append(item)
        return items

    breeding = data.get("breeding")
    if isinstance(breeding, dict):
        result["breeding"] = {"sampled": int(breeding.get("sampled") or 0),
                              "babies": breeding_list("babies"), "gestating": breeding_list("gestating")}
    return result


KIOSK_TYPES = ("tame", "tame_lost", "death", "kill_player", "kill_tame", "hunt", "birth", "gestation",
               "join", "leave", "craft", "build", "destroyed", "tribe_log")
KIOSK_DEFAULTS = {"news": {t: t != "leave" for t in KIOSK_TYPES}, "ticker": {t: True for t in KIOSK_TYPES},
                  "facts": True, "autozoom": True, "story_secs": 9}


def clean_kiosk(data, base=None):
    """Merge a kiosk settings update over the current settings, dropping anything unknown."""
    out = json.loads(json.dumps(base or KIOSK_DEFAULTS))
    if not isinstance(data, dict):
        raise ValueError("kiosk settings must be an object")
    for group in ("news", "ticker"):
        for t, on in (data.get(group) or {}).items():
            if t in KIOSK_TYPES and isinstance(on, bool):
                out[group][t] = on
    for k in ("facts", "autozoom"):
        if isinstance(data.get(k), bool):
            out[k] = data[k]
    if _num(data.get("story_secs"), 3, 60):
        out["story_secs"] = int(data["story_secs"])
    return out


def live_view(live):
    if not live or time.time() - live["recv"] > LIVE_FRESH:
        return None
    return {k: live[k] for k in ("t", "interval", "players", "day_time", "weather", "breeding") if k in live}


def map_cal(name, maps, geo=None, override=None):
    """Shipped maps.json < the map's own GPS settings from the plugin < "maps" in server.json."""
    base = dict(maps.get(name) or {"title": re.sub(r"_WP$", "", name or "").replace("_", " ")})
    for layer in (geo_cal(geo), (override or {}).get(name)):
        if layer:
            for k in CAL_KEYS:
                base.pop(k, None)
            base.update(layer)
    return norm_cal(base)


def map_data(store, inst, online, maps, hours=24, live=None, geo=None, override=None):
    since = int(time.time()) - max(hours, 24) * 3600
    pos = store.events(inst, ["pos"], since) or store.events(inst, ["pos"])[-1:]
    name = (live or {}).get("map") or (pos[-1].get("map") if pos else None)
    if not pos and not name:
        return None
    last = pos[-1] if pos and pos[-1].get("map") in (name, None) else {"t": (live or {}).get("t", 0)}
    geo = geo if geo is not None else (live or {}).get("geo")
    return {"map": name, "cal": map_cal(name, maps, geo, override), "t": last.get("t", 0),
            "players": [dict(pl, online=pl["name"] in online) for pl in last.get("players", [])],
            "dinos": last.get("dinos", []), "pins": store.pins(name),
            "resources": store.resources(inst, name),
            "live": live_view(live)}


def game_status(ev):
    """Installed vs newest ARK server build as reported by the agent's hourly check."""
    if not ev:
        return None
    build, latest = str(ev.get("build") or ""), str(ev.get("latest") or "")
    newer = build.isdigit() and latest.isdigit() and int(latest) > int(build)
    notes_version = ev.get("latest_version") if newer else ev.get("version")
    notes_url = patch_notes.link(notes_version, ev.get("notes_heading"))
    return {"version": ev.get("version"), "build": build or None, "installed": ev.get("installed"),
            "latest": latest or None, "latest_version": ev.get("latest_version") if newer else None,
            "released": ev.get("released"), "checked": ev.get("t"), "update": newer,
            "patch_notes": {"version": notes_version if notes_url else None, "url": notes_url or patch_notes.TOPIC}}


def summary(store, inst, hours=24, maps=MAPS, live=None, geo=None, override=None):
    now = int(time.time())
    ev = store.events(inst, ["start", "join", "leave", "tame", "tame_lost", "tame_starved", "death", "kill",
                             "tribe_log", "craft", "build", "destroyed", "birth", "gestation"])
    plugin_kills = [e for e in ev if e["type"] == "kill"]

    def actor_name(actor):
        return actor.get("name") or actor.get("species") or actor.get("kind") or "unknown"

    def duplicate_legacy(e):
        if e["type"] == "death":
            return any((k.get("victim") or {}).get("kind") == "player"
                       and (k.get("victim") or {}).get("name", "").casefold() == e.get("player", "").casefold()
                       and abs(k["t"] - e["t"]) <= 15 for k in plugin_kills)
        if e["type"] == "tame_lost":
            return any((k.get("victim") or {}).get("kind") == "tame"
                       and (k.get("victim") or {}).get("name", "").casefold() == e.get("dino", "").casefold()
                       and (not e.get("tribe") or not (k.get("victim") or {}).get("tribe")
                            or (k.get("victim") or {}).get("tribe", "").casefold() == e["tribe"].casefold())
                       and abs(k["t"] - e["t"]) <= 15 for k in plugin_kills)
        return False

    ev = [e for e in ev if not duplicate_legacy(e)]
    starved = {(e["tribe_id"], e["dino"], e["level"]): e["t"] for e in ev if e["type"] == "tame_starved"}
    perf = store.events(inst, ["perf"], now - hours * 3600)
    latest_perf = perf[-1] if perf else store.events(inst, ["perf"])[-1:]
    latest_perf = latest_perf if isinstance(latest_perf, dict) else (latest_perf[0] if latest_perf else None)
    saves = store.events(inst, ["save"], now - hours * 3600)
    roster_t, roster = store.roster(inst)
    first = store.events(inst, ["perf", "start", "join"])[:1]

    # character name <-> platform name (joins use platform name, tribe events the character name)
    plat2char = {p["platform"]: p["character"] for p in roster["players"] if p.get("platform") and p.get("character")}
    char_tribe = {}
    for tr in roster["tribes"]:
        for m in tr["members"]:
            char_tribe[m] = tr["name"]

    players = collections.defaultdict(lambda: {"deaths": 0, "killers": collections.Counter(), "tames": 0,
                                               "kills": 0, "dino_kills": 0, "player_kills": 0,
                                               "sessions": 0, "playtime": 0, "last_seen": 0, "online": False,
                                               "tribe": "", "platform": ""})
    for pl, ch in plat2char.items():
        players[ch]["platform"] = pl
    for ch, tn in char_tribe.items():
        players[ch]["tribe"] = tn

    open_s = {}
    starts = [e["t"] for e in ev if e["type"] == "start"]
    tribes = collections.defaultdict(lambda: {"tames": 0, "lost": 0, "deaths": 0, "species": collections.Counter(),
                                              "lost_by": collections.Counter(), "last": 0})
    tamed_species, lost_species, lost_by, death_by, dino_kills_by = (collections.Counter() for _ in range(5))
    crafted = collections.defaultdict(collections.Counter)
    unattributed_crafts = collections.Counter()
    feed = []
    map_kills = []
    species = collections.defaultdict(lambda: {"tamed": 0, "lost": 0, "starved": 0, "max_level": 0,
                                               "killers": collections.Counter(), "tames": {}})

    def close(name, t):
        if name in open_s:
            ch = plat2char.get(name, name)
            players[ch]["playtime"] += max(0, t - open_s.pop(name))

    for e in ev:
        typ = e["type"]
        if typ == "start":
            for n in list(open_s):
                close(n, e["t"])
        elif typ == "join":
            ch = plat2char.get(e["name"], e["name"])
            close(e["name"], e["t"])
            open_s[e["name"]] = e["t"]
            players[ch]["sessions"] += 1
            players[ch]["last_seen"] = e["t"]
            players[ch]["platform"] = e["name"]
        elif typ == "leave":
            close(e["name"], e["t"])
            players[plat2char.get(e["name"], e["name"])]["last_seen"] = e["t"]
        elif typ == "tame":
            tr = tribes[e.get("tribe") or "(no tribe)"]
            tr["tames"] += 1
            tr["species"][e["species"]] += 1
            tr["last"] = e["t"]
            tamed_species[e["species"]] += 1
            sp = species[e["species"]]
            sp["tamed"] += 1
            sp["max_level"] = max(sp["max_level"], e.get("level") or 0)
            sp["tames"][(e.get("tribe") or "", e["dino"])] = {"name": e["dino"], "level": e.get("level"), "t": e["t"],
                                                              "tribe": e.get("tribe") or "", "player": e.get("player") or ""}
            if e.get("player"):
                players[e["player"]]["tames"] += 1
                players[e["player"]]["last_seen"] = max(players[e["player"]]["last_seen"], e["t"])
        elif typ == "tame_lost":
            tr = tribes[e["tribe"]]
            tr["lost"] += 1
            tr["last"] = e["t"]
            if not e.get("killer") and abs(starved.get((e["tribe_id"], e["dino"], e["level"]), -99) - e["t"]) <= 5:
                e["killer"] = "Starvation"
            k = e.get("killer") or (e.get("cause") if e.get("cause") not in (None, "killed") else "unknown")
            tr["lost_by"][k] += 1
            lost_species[e["species"]] += 1
            sp = species[e["species"]]
            sp["lost"] += 1
            sp["starved"] += k == "Starvation"
            sp["killers"][k] += 1
            d = sp["tames"].get((e["tribe"], e["dino"]))
            if d:
                d.update(lost=e["t"], killer=k)
            lost_by[k] += 1
        elif typ == "death":
            p = players[e["player"]]
            p["deaths"] += 1
            p["killers"][e.get("killer") or "unknown"] += 1
            if e.get("tribe"):
                p["tribe"] = p["tribe"] or e["tribe"]
                tribes[e["tribe"]]["deaths"] += 1
                tribes[e["tribe"]]["last"] = e["t"]
            death_by[e.get("killer") or "unknown"] += 1
        elif typ == "kill":
            victim, killer = e.get("victim") or {}, e.get("killer") or {}
            victim_kind, killer_kind = victim.get("kind"), killer.get("kind")
            victim_name, killer_name = actor_name(victim), actor_name(killer)
            e = dict(e, killer_label=killer_name)
            if victim_kind == "player":
                p = players[victim_name]
                p["deaths"] += 1
                p["killers"][killer_name] += 1
                p["tribe"] = p["tribe"] or victim.get("tribe", "")
                p["last_seen"] = max(p["last_seen"], e["t"])
                if victim.get("tribe"):
                    tr = tribes[victim["tribe"]]
                    tr["deaths"] += 1
                    tr["last"] = e["t"]
                death_by[killer_name] += 1
                if killer_kind == "player":
                    players[killer_name]["player_kills"] += 1
                    players[killer_name]["kills"] += 1
            elif victim_kind == "tame":
                tribe = victim.get("tribe") or "(no tribe)"
                species_name = victim.get("species") or "Unknown"
                dino = victim.get("name") or species_name
                tr = tribes[tribe]
                tr["lost"] += 1
                tr["last"] = e["t"]
                tr["lost_by"][killer_name] += 1
                lost_species[species_name] += 1
                sp = species[species_name]
                sp["lost"] += 1
                sp["killers"][killer_name] += 1
                d = sp["tames"].get((victim.get("tribe") or "", dino))
                if d:
                    d.update(lost=e["t"], killer=killer_name)
                lost_by[killer_name] += 1
                e["tribe"] = victim.get("tribe", "")
                e["dino"] = dino
                e["species"] = species_name
                e["level"] = victim.get("level")
            if killer_kind == "player" and victim_kind in ("wild", "tame"):
                killer_player = players[killer_name]
                killer_player["kills"] += 1
                killer_player["dino_kills"] += 1
                killer_player["tribe"] = killer_player["tribe"] or killer.get("tribe", "")
                dino_kills_by[killer_name] += 1
            if e["t"] >= now - max(hours, 24) * 3600 and all(
                    isinstance(e.get(k), (int, float)) for k in ("x", "y")):
                map_kills.append(e)
        elif typ == "tribe_log":
            tribes[e["tribe"]]["last"] = e["t"]
        elif typ == "craft":
            player = e.get("player")
            counts = crafted[player] if player else unattributed_crafts
            counts[e.get("item") or "?"] += int(e.get("qty", 1))
        if typ in ("join", "leave", "tame", "tame_lost", "death", "kill", "tribe_log", "craft",
                   "build", "destroyed", "birth", "gestation"):
            feed.append(e)

    # sessions still open after the last server start are online right now
    last_start = starts[-1] if starts else 0
    online = []
    for name, t0 in open_s.items():
        if t0 >= last_start:
            ch = plat2char.get(name, name)
            players[ch]["online"] = True
            players[ch]["playtime"] += now - t0
            online.append(ch)

    tribe_rows = []
    names = {tr["name"] for tr in roster["tribes"]} | set(tribes)
    for n in sorted(names):
        r = next((x for x in roster["tribes"] if x["name"] == n), {})
        s = tribes.get(n) or {"tames": 0, "lost": 0, "deaths": 0, "species": {}, "lost_by": {}, "last": 0}
        tribe_rows.append({"name": n, "members": r.get("members", []), "dinos_now": r.get("dinos"),
                           "tames": s["tames"], "lost": s["lost"], "deaths": s["deaths"], "last": s["last"],
                           "top_species": collections.Counter(s["species"]).most_common(5),
                           "lost_by": collections.Counter(s["lost_by"]).most_common(5)})

    player_rows = []
    for n, p in players.items():
        player_rows.append({"name": n, "platform": p["platform"] if p["platform"] != n else "",
                            "tribe": p["tribe"], "online": p["online"], "deaths": p["deaths"],
                            "top_killer": p["killers"].most_common(1)[0] if p["killers"] else None,
                            "tames": p["tames"], "kills": p["kills"], "dino_kills": p["dino_kills"],
                            "player_kills": p["player_kills"], "sessions": p["sessions"], "playtime": p["playtime"],
                            "last_seen": p["last_seen"],
                            "crafted": sum(crafted.get(n, {}).values()) if crafted else 0})
    player_rows.sort(key=lambda x: (-x["online"], -x["last_seen"]))

    step = max(1, len(perf) // 360)
    pts = [perf[i] for i in range(0, len(perf), step)]
    spikes = sum(1 for p in perf if (p.get("gtmax") or 0) >= 250)
    world = map_data(store, inst, set(online), maps, hours, live, geo, override)
    if world is not None:
        world["kills"] = sorted(map_kills, key=lambda e: e["t"])[-100:]
        snapshots = store.events(inst, ["pos"], now - max(hours, 24) * 3600)
        death_trails = []
        for event in world["kills"]:
            victim = event.get("victim") or {}
            if victim.get("kind") != "player" or not victim.get("name"):
                continue
            points = []
            for snapshot in snapshots:
                age = event["t"] - snapshot["t"]
                if 0 <= age <= 3600:
                    player = next((p for p in snapshot.get("players", [])
                                   if p.get("name", "").casefold() == victim["name"].casefold()
                                   and all(isinstance(p.get(k), (int, float)) for k in ("x", "y"))), None)
                    if player:
                        point = {"x": player["x"], "y": player["y"], "t": snapshot["t"]}
                        if not points or point != points[-1]:
                            points.append(point)
            if points:
                points = points[-4:]
                points.append({"x": event["x"], "y": event["y"], "t": event["t"]})
                death_trails.append({"id": event.get("id"), "victim": victim["name"], "points": points})
        world["death_trails"] = death_trails

    local_midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    day_start = int(local_midnight.timestamp())
    today = [e for e in ev if e["t"] >= day_start]
    daily = {
        "date": day_start,
        "tames": sum(e["type"] == "tame" for e in today),
        "deaths": sum(e["type"] == "death" or
                      (e["type"] == "kill" and (e.get("victim") or {}).get("kind") == "player") for e in today),
        "tame_losses": sum(e["type"] == "tame_lost" or
                           (e["type"] == "kill" and (e.get("victim") or {}).get("kind") == "tame") for e in today),
        "crafts": sum(int(e.get("qty", 1)) for e in today if e["type"] == "craft"),
        "joins": sum(e["type"] == "join" for e in today),
        "kills": sum(e["type"] == "kill" and (e.get("killer") or {}).get("kind") == "player" for e in today),
        "structures_built": sum(int(e.get("qty", 1)) for e in today if e["type"] == "build"),
        "structures_destroyed": sum(int(e.get("qty", 1)) for e in today if e["type"] == "destroyed"),
        "births": sum(e["type"] == "birth" for e in today),
    }

    health = {"status": "unknown", "message": "No performance samples yet.", "age": None, "fps": None}
    if latest_perf:
        age = max(0, now - int(latest_perf["t"]))
        fps = latest_perf.get("fps")
        health = {"status": "healthy", "message": "Performance telemetry is current.",
                  "age": age, "fps": fps}
        if age > PERF_STALE_SECONDS:
            health.update(status="stale", message="No performance heartbeat for 10 minutes; check the server and agent.")
        elif isinstance(fps, (int, float)) and fps < 10:
            health.update(status="critical", message="Server FPS is critically low.")
        elif isinstance(fps, (int, float)) and fps < 20:
            health.update(status="warning", message="Server FPS is below 20.")
        elif not isinstance(fps, (int, float)):
            health.update(status="unknown", message="Latest performance sample has no FPS value.")
    return {
        "instance": inst, "now": now, "tracking_since": first[0]["t"] if first else None,
        "roster_updated": roster_t,
        "health": health, "daily": daily, "live": live_view(live), "game": game_status(store.latest(inst, "gamever")),
        "overview": {"online": sorted(online), "players_known": len([p for p in player_rows if p["sessions"] or p["deaths"] or p["kills"]]),
                     "tribes": len(tribe_rows), "tames": sum(tamed_species.values()),
                     "tames_lost": sum(lost_species.values()), "deaths": sum(death_by.values()),
                     "dinos_now": perf[-1]["npc"] if perf else None,
                     "structures_now": perf[-1].get("structures") if perf else None,
                     "fps": perf[-1]["fps"] if perf else None, "frame_ms": perf[-1]["gt"] if perf else None,
                     "spikes": spikes, "saves": len(saves),
                     "save_avg": round(sum(s["secs"] for s in saves) / len(saves), 2) if saves else None,
                     "save_max": max((s["secs"] for s in saves), default=None)},
        "perf": [{"t": p["t"], "fps": p["fps"], "gt": p["gt"], "gtmax": p["gtmax"],
                  "players": p["players"], "npc": p.get("npc"), "structures": p.get("structures")} for p in pts],
        "saves": [{"t": s["t"], "secs": s["secs"]} for s in saves],
        "tribes": tribe_rows,
        "players": player_rows,
        "player_details": store.details(inst),
        "species": {n: {"tamed": v["tamed"], "lost": v["lost"], "starved": v["starved"], "max_level": v["max_level"],
                        "killers": v["killers"].most_common(5),
                        "tames": sorted(v["tames"].values(), key=lambda d: -d["t"])[:100]} for n, v in species.items()},
        "tamed_species": tamed_species.most_common(15),
        "lost_species": lost_species.most_common(15),
        "lost_by": lost_by.most_common(10),
        "death_by": death_by.most_common(10),
        "crafted": {p: c.most_common(20) for p, c in crafted.items()},
        "unattributed_crafts": unattributed_crafts.most_common(20),
        "dino_kills_by": dino_kills_by.most_common(10),
        "crafting_source": bool(crafted or unattributed_crafts),
        "feed": feed[-80:][::-1],
        "world": world,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "Arkhimedes/" + __version__
    timeout = 30  # drop idle/slow clients (matters when the page is public)

    def log_message(self, fmt, *args):
        pass

    def _ip(self):
        """Visitor IP; behind a trusted reverse proxy (Caddy, nginx) the last X-Forwarded-For hop."""
        try:
            ip = _ip(self.client_address[0])
            fwd = self.headers.get("X-Forwarded-For")
            if fwd and any(ip in net for net in self.server.proxies):
                ip = _ip(fwd.split(",")[-1].strip())
            return ip
        except ValueError:
            return None

    def _allowed(self):
        ip = self._ip()
        return ip is not None and any(ip in net for net in self.server.allow)

    def _key_ok(self):
        """Admin key check, with a lockout after repeated wrong keys from one address."""
        ip, now, fails = str(self._ip()), time.time(), self.server.key_fails
        recent = [t for t in fails.get(ip, []) if now - t < KEY_LOCKOUT]
        if len(recent) >= KEY_MAX_FAILS:
            return False
        if hmac.compare_digest(self.headers.get("X-Stats-Key", ""), self.server.key):
            return True
        fails[ip] = recent + [now]
        return False

    def _send(self, code, body, ctype="application/json", cache=False):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        zipped = (len(body) > 1024 and not ctype.startswith("image/")
                  and "gzip" in self.headers.get("Accept-Encoding", ""))
        if zipped:
            body = gzip.compress(body, 6)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if self.server.tls:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if not self.server.public and not self._allowed():
            return self._send(403, "local network only\n", "text/plain")
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/":
            with open(os.path.join(HERE, "page.html"), "rb") as fh:
                page = fh.read().replace(b"__ARKHIMEDES_VERSION__", __version__.encode())
                return self._send(200, page, "text/html; charset=utf-8")
        if u.path == "/api/instances":
            return self._send(200, self.server.store.instances())
        if u.path == "/api/summary":
            inst = q.get("instance", [""])[0]
            if inst not in self.server.store.instances():
                return self._send(404, {"error": "unknown instance"})
            hours = min(168, max(1, int(q.get("hours", ["24"])[0] or 24)))
            live = self.server.live.get(inst)
            name = (live or {}).get("map") or self.server.geo.get("_last", {}).get(inst)
            res = summary(self.server.store, inst, hours, self.server.maps, live,
                          self.server.geo.get(name), self.server.map_override)
            res["kiosk"] = self.server.store.kiosk()
            return self._send(200, res)
        if u.path == "/api/kiosk":
            return self._send(200, self.server.store.kiosk())
        if u.path == "/api/live":
            return self._send(200, live_view(self.server.live.get(q.get("instance", [""])[0])) or {"players": None})
        if u.path == "/api/heat":
            days = int(q.get("days", ["0"])[0] or 0)
            return self._send(200, self.server.store.heat(q.get("instance", [""])[0], max(0, min(days, 3650)),
                                                          q.get("player", [""])[0][:64]))
        if u.path == "/img/item":
            name = q.get("name", [""])[0].strip()
            if not SPECIES_RE.match(name):
                return self._send(400, {"error": "bad item name"})
            img = self.server.wiki.image(name, "item")
            return self._send(200, img, "image/png", cache=True) if img else self._send(404, {"error": "no image"})
        if u.path in ("/api/species", "/img/species"):
            name = q.get("name", [""])[0].strip()
            if not SPECIES_RE.match(name):
                return self._send(400, {"error": "bad species name"})
            if u.path == "/api/species":
                return self._send(200, self.server.wiki.info(name))
            img = self.server.wiki.image(name, "dossier" if q.get("kind", [""])[0] == "dossier" else "icon")
            return self._send(200, img, "image/png", cache=True) if img else self._send(404, {"error": "no image"})
        if u.path.startswith("/maps/"):
            name = os.path.basename(u.path)
            if name in {m.get("image") for m in self.server.maps.values()}:
                fp = os.path.join(self.server.maps_dir, name)
                if os.path.isfile(fp):
                    with open(fp, "rb") as fh:
                        return self._send(200, fh.read(), "image/png", cache=True)
        return self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/api/ingest", "/api/pins", "/api/live", "/api/kiosk"):
            return self._send(404, {"error": "not found"})
        # agents may only post from the allow list; pins and kiosk settings can be edited (with the key)
        # from anywhere the page is visible
        page_edit = path in ("/api/pins", "/api/kiosk")
        if not (self._allowed() or (page_edit and self.server.public)) or not self._key_ok():
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20_000_000:
            return self._send(413, {"error": "too large"})
        try:
            data = json.loads(self.rfile.read(n))
            if path == "/api/pins":
                return self._send(200, {"ok": True, "result": self.server.store.pin_edit(data)})
            if path == "/api/kiosk":
                return self._send(200, {"ok": True, "kiosk": self.server.store.kiosk_set(data)})
            inst = str(data["instance"])[:64]
            if path == "/api/live":
                return self._send(200, {"ok": True, "trail": self._live(inst, data)})
            added = self.server.store.ingest(inst, data.get("events") or [], data.get("roster"))
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(400, {"error": str(exc)})
        return self._send(200, {"ok": True, "added": added})


    def _live(self, inst, data):
        live = dict(clean_live(data), recv=time.time())
        # details go to the database (kept for offline profiles), not into the 2 s live feed
        rows = [(p["name"], live["t"], p.pop("detail")) for p in live["players"] if "detail" in p]
        if rows:
            self.server.store.set_details(inst, rows)
        prev = self.server.live.get(inst) or {}
        live["saved"] = prev.get("saved", 0)
        moving = [p for p in live["players"] if "x" in p]
        if moving and live["t"] - live["saved"] >= LIVE_TRAIL_EVERY:
            ev = {"id": "live-%s-%d" % (inst, live["t"]), "t": live["t"], "type": "live",
                  "players": [{k: p[k] for k in ("name", "tribe", "x", "y", "z")} for p in moving]}
            self.server.store.ingest(inst, [ev], None)
            live["saved"] = live["t"]
        # heat map: seconds spent per cell, capped so a gap in updates doesn't count as time spent
        if prev.get("players") is not None:
            secs = max(0, min(live["t"] - prev.get("t", live["t"]), 10))
            with self.server.heat_lock:
                for p in moving:
                    self.server.heat_buf[(inst, live["t"] // 86400, p["name"],
                                          int(p["x"] // HEAT_CELL), int(p["y"] // HEAT_CELL))] += secs
                if time.time() - self.server.heat_flushed[0] >= HEAT_FLUSH:
                    buf = self.server.heat_buf.copy()
                    self.server.heat_buf.clear()
                    self.server.heat_flushed[0] = time.time()
                    self.server.store.heat_add(+buf)
        self.server.live[inst] = live
        if live.get("map") and (live.get("geo") != self.server.geo.get(live["map"])
                                or self.server.geo.get("_last", {}).get(inst) != live["map"]):
            self.server.geo[live["map"]] = live.get("geo")
            self.server.geo.setdefault("_last", {})[inst] = live["map"]
            save_json(self.server.geo_path, self.server.geo)
        return live["saved"] == live["t"]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    tls = False


def tls_context(cert, key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)

    def reload():  # pick up renewed certificates (e.g. Let's Encrypt) without a restart
        seen = os.path.getmtime(cert)
        while True:
            time.sleep(3600)
            try:
                if os.path.getmtime(cert) != seen:
                    ctx.load_cert_chain(cert, key)
                    seen = os.path.getmtime(cert)
                    print("reloaded TLS certificate", flush=True)
            except (OSError, ssl.SSLError) as exc:
                print("TLS certificate reload failed: %s" % exc, flush=True)
    threading.Thread(target=reload, daemon=True).start()
    return ctx


def run(cfg_path):
    cfg = json.load(open(os.path.expanduser(cfg_path), encoding="utf-8-sig"))
    store = Store(os.path.expanduser(cfg.get("db", os.path.join(DATA_HOME, "stats.db"))))
    geo_path = os.path.join(os.path.dirname(store.path), "geo.json")
    shared = dict(
        store=store, key=cfg["key"], live={}, key_fails={},
        public=bool(cfg.get("public", False)),
        allow=[ipaddress.ip_network(n) for n in cfg.get("allow", DEFAULT_ALLOW)],
        proxies=[ipaddress.ip_network(n) for n in cfg.get("trusted_proxies", [])],
        heat_buf=collections.Counter(), heat_lock=threading.Lock(), heat_flushed=[time.time()],
        maps=load_maps(cfg.get("maps")), geo_path=geo_path, geo=load_json(geo_path),
        map_override={k: v for k, v in (cfg.get("maps") or {}).items() if any(f in v for f in ("gps", "lat0", "min"))},
        wiki=Wiki(os.path.expanduser(cfg.get("species_dir", os.path.join(DATA_HOME, "species")))),
        maps_dir=os.path.expanduser(cfg.get("maps_dir", os.path.join(DATA_HOME, "maps"))))
    host = cfg.get("host", "0.0.0.0")
    servers = []
    if cfg.get("port", 8791):
        servers.append(Server((host, int(cfg.get("port", 8791))), Handler))
    if cfg.get("tls_cert"):
        tls = Server((host, int(cfg.get("tls_port", 8443))), Handler)
        ctx = tls_context(os.path.expanduser(cfg["tls_cert"]), os.path.expanduser(cfg.get("tls_key", cfg["tls_cert"])))
        # handshake in the request thread, so a slow client can't stall accept()
        tls.socket = ctx.wrap_socket(tls.socket, server_side=True, do_handshake_on_connect=False)
        tls.tls = True
        servers.append(tls)
    if not servers:
        sys.exit("nothing to serve: set port and/or tls_cert in %s" % cfg_path)
    for srv in servers:
        srv.__dict__.update(shared)
        print("Arkhimedes %s on %s://%s:%s" % ("public page" if srv.public else "LAN page",
                                               "https" if srv.tls else "http", *srv.server_address[:2]), flush=True)
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers[0].serve_forever()
