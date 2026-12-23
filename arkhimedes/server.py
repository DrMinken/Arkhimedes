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
from . import tribes as tribelinks
from .auth import PERMS, Accounts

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
        only = None
        if isinstance(player, (list, tuple, set)):
            only = set(player)
            if not only:
                return {"cell": HEAT_CELL, "cells": [], "players": []}
            q += " AND player IN (%s)" % ",".join("?" * len(only))
            args += sorted(only)
        elif player:
            q += " AND player=?"
            args.append(player)
        with self.lock:
            cells = [[r[0], r[1], round(r[2])] for r in self.db.execute(q + " GROUP BY cx, cy", args)]
            names = [r[0] for r in self.db.execute("SELECT DISTINCT player FROM heat WHERE instance=? ORDER BY player",
                                                   (instance,))]
        if only is not None:
            names = [n for n in names if n in only]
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

    def setting(self, key, default=None):
        with self.lock:
            row = self.db.execute("SELECT data FROM settings WHERE key=?", (key,)).fetchone()
        try:
            return json.loads(row[0]) if row else default
        except ValueError:
            return default

    def setting_set(self, key, value):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES(?, ?)", (key, json.dumps(value)))

    def last_events(self):
        with self.lock:
            return dict(self.db.execute("SELECT instance, MAX(t) FROM events GROUP BY instance"))

    def history(self, instances, types=None, text="", player="", since=0, until=0, before=None, limit=100, who=None):
        """Newest first; `before` is the (t, id) of the last row already shown; `who` = (tribe, member names)
        keeps only that tribe's events."""
        types = [t for t in (types or HISTORY_TYPES) if t in HISTORY_TYPES] or list(HISTORY_TYPES)
        q = ("SELECT id, instance, data FROM events WHERE instance IN (%s) AND type IN (%s)"
             % (",".join("?" * len(instances)), ",".join("?" * len(types))))
        args = [*instances, *types]
        if since:
            q += " AND t>=?"
            args.append(int(since))
        if until:
            q += " AND t<=?"
            args.append(int(until))
        if before:
            q += " AND (t<? OR (t=? AND id<?))"
            args += [int(before[0]), int(before[0]), str(before[1])]
        if player:
            q += (" AND EXISTS (SELECT 1 FROM json_tree(events.data) WHERE key IN ('player','name') "
                  "AND type='text' AND lower(value)=lower(?))")
            args.append(player)
        if text:
            q += (" AND EXISTS (SELECT 1 FROM json_tree(events.data) WHERE type='text' AND key NOT IN ('id','type') "
                  "AND instr(lower(value), lower(?))>0)")
            args.append(text)
        if who:
            tribe, members = who
            conds = ["lower(json_extract(data,'$.%s'))=lower(?)" % k for k in ("tribe", "victim.tribe", "killer.tribe")]
            args += [tribe] * 3
            members = sorted({m.casefold() for m in members})
            if members:
                ph = ",".join("?" * len(members))
                conds += ["lower(json_extract(data,'$.%s')) IN (%s)" % (k, ph) for k in ("player", "name")]
                conds += ["(json_extract(data,'$.%s.kind')='player' AND lower(json_extract(data,'$.%s.name')) IN (%s))"
                          % (k, k, ph) for k in ("victim", "killer")]
                args += members * 4
            q += " AND (" + " OR ".join(conds) + ")"
        q += " ORDER BY t DESC, id DESC LIMIT ?"
        args.append(int(limit))
        with self.lock:
            rows = self.db.execute(q, args).fetchall()
        out = []
        for eid, inst, data in rows:
            e = json.loads(data)
            e.update(id=eid, instance=inst)
            if e["type"] == "kill":
                k = e.get("killer") or {}
                e["killer_label"] = k.get("name") or k.get("species") or k.get("kind") or "unknown"
            out.append(e)
        return out


    def tribe_resources(self, instance, map_name, tribe):
        """Resource map markers built only from one tribe's own harvests."""
        with self.lock:
            rows = self.db.execute("SELECT data FROM events WHERE instance=? AND type='resource' "
                                   "AND lower(json_extract(data,'$.tribe'))=lower(?) AND json_extract(data,'$.map')=? "
                                   "ORDER BY t", (instance, tribe, map_name)).fetchall()
        r2, cell, grid, out = RESOURCE_MERGE_RADIUS ** 2, RESOURCE_MERGE_RADIUS, {}, []
        for (data,) in rows:
            e = json.loads(data)
            cat = resource_category(e.get("item"))
            if cat is None or not isinstance(e.get("x"), (int, float)) or not isinstance(e.get("y"), (int, float)):
                continue
            cx, cy = int(e["x"] // cell), int(e["y"] // cell)
            best, bd = None, r2
            for gx in (cx - 1, cx, cx + 1):
                for gy in (cy - 1, cy, cy + 1):
                    for m in grid.get((gx, gy), ()):
                        d = (m["x"] - e["x"]) ** 2 + (m["y"] - e["y"]) ** 2
                        if d <= bd:
                            best, bd = m, d
            if best is None:
                best = {"id": "t%d" % len(out), "x": e["x"], "y": e["y"], "hits": 0, "last_seen": 0, "resources": {}}
                out.append(best)
                grid.setdefault((cx, cy), []).append(best)
            n = best["hits"] + 1
            best.update(x=(best["x"] * best["hits"] + e["x"]) / n, y=(best["y"] * best["hits"] + e["y"]) / n, hits=n,
                        last_seen=max(best["last_seen"], int(e["t"])))
            best["resources"].setdefault(cat, {"hits": 0})["hits"] += 1
        return sorted(out, key=lambda m: -m["last_seen"])

    def tribe_collected(self, instance, tribe):
        with self.lock:
            rows = self.db.execute("SELECT json_extract(data,'$.item'), SUM(COALESCE(json_extract(data,'$.qty'),1)) "
                                   "FROM events WHERE instance=? AND type='resource' "
                                   "AND lower(json_extract(data,'$.tribe'))=lower(?) GROUP BY 1 ORDER BY 2 DESC LIMIT 30",
                                   (instance, tribe)).fetchall()
        return [[item or "?", int(n)] for item, n in rows]

    def tribe_board(self, instance):
        """Per-tribe totals for the optional leaderboard: only counts, never positions or names of members."""
        with self.lock:
            q = ("SELECT json_extract(data,'$.tribe'), type, COUNT(*) FROM events WHERE instance=? "
                 "AND type IN ('tame','tame_lost','birth') AND json_extract(data,'$.tribe')<>'' GROUP BY 1, 2")
            counts = self.db.execute(q, (instance,)).fetchall()
        _, roster = self.roster(instance)
        board = {tr["name"]: {"name": tr["name"], "members": len(tr.get("members") or []), "dinos_now": tr.get("dinos"),
                              "tames": 0, "lost": 0, "births": 0} for tr in roster.get("tribes", [])}
        for tribe, typ, n in counts:
            row = board.setdefault(tribe, {"name": tribe, "members": None, "dinos_now": None,
                                           "tames": 0, "lost": 0, "births": 0})
            row[{"tame": "tames", "tame_lost": "lost", "birth": "births"}[typ]] = n
        return sorted(board.values(), key=lambda r: (-r["tames"], r["name"]))


def image_type(data):
    return ("image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            else "image/png")


class MapImages:
    """Map pictures in maps_dir; a missing one is downloaded once from the ARK wiki (maps.json "wiki")."""

    def __init__(self, folder, maps):
        self.dir, self.maps, self.lock, self.failed = folder, maps, threading.Lock(), {}

    def get(self, image):
        info = next((m for m in self.maps.values() if m.get("image") == image), None)
        if not info:
            return None
        fp = os.path.join(self.dir, image)
        if os.path.isfile(fp):
            with open(fp, "rb") as fh:
                return fh.read()
        if not info.get("wiki") or time.time() - self.failed.get(image, 0) < 3600:
            return None
        with self.lock:
            if not os.path.isfile(fp):
                try:
                    self.download(image, info["wiki"])
                except (OSError, ValueError) as exc:
                    self.failed[image] = time.time()
                    print("map image %s: %s" % (image, exc), file=sys.stderr)
                    return None
        with open(fp, "rb") as fh:
            return fh.read()

    def download(self, image, wiki_file):
        url = WIKI + "/wiki/Special:FilePath/" + urllib.parse.quote(wiki_file.replace(" ", "_"))
        req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(40_000_000)
        if not r.headers.get("Content-Type", "").startswith("image/") or len(data) < 10_000:
            raise ValueError("the wiki did not return a picture")
        os.makedirs(self.dir, exist_ok=True)
        fp = os.path.join(self.dir, image)
        with open(fp + ".tmp", "wb") as fh:
            fh.write(data)
        os.replace(fp + ".tmp", fp)
        return len(data)


def download_maps(cfg_path, only=None):
    """python3 -m arkhimedes maps SERVER_CONFIG.json [MAP]: fetch every map picture that is not there yet."""
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    maps = load_maps(cfg.get("maps"))
    imgs = MapImages(os.path.expanduser(cfg.get("maps_dir", os.path.join(DATA_HOME, "maps"))), maps)
    bad = 0
    for name, m in sorted(maps.items()):
        if only and only not in (name, m.get("title")) or not m.get("image"):
            continue
        fp = os.path.join(imgs.dir, m["image"])
        if os.path.isfile(fp):
            print("%-18s already there (%s)" % (name, fp))
        elif not m.get("wiki"):
            print("%-18s no wiki picture known - add your own %s" % (name, fp))
        else:
            try:
                print("%-18s downloaded %.1f MB from the ARK wiki" % (name, imgs.download(m["image"], m["wiki"]) / 1e6))
            except (OSError, ValueError) as exc:
                bad += 1
                print("%-18s failed: %s" % (name, exc))
    print("Map pictures come from the ARK wiki (https://ark.wiki.gg) - credit its editors, and keep them for your own server.")
    return 1 if bad else 0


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

    taming = []
    for dino in (data.get("taming") or [])[:300] if isinstance(data.get("taming"), list) else []:
        if not isinstance(dino, dict) or not dino.get("species"):
            continue
        item = {"species": str(dino["species"])[:64], "tribe": str(dino.get("tribe") or "")[:64]}
        if _num(dino.get("id"), 1, 9e15):
            item["id"] = int(dino["id"])
        if _num(dino.get("level"), 1, 100000):
            item["level"] = int(dino["level"])
        for key in ("torpor", "max_torpor"):
            if _num(dino.get(key), 0, 1e9):
                item[key] = round(float(dino[key]), 2)
        if _num(dino.get("progress"), 0, 1):
            item["progress"] = float(dino["progress"])
        if _num(dino.get("eta_seconds"), 0, 604800):
            item["eta_seconds"] = int(dino["eta_seconds"])
        if dino.get("player"):
            item["player"] = str(dino["player"])[:64]
        taming.append(item)
    if "taming" in data:
        result["taming"] = taming
    return result


KIOSK_TYPES = ("tame", "tame_lost", "death", "kill_player", "kill_tame", "hunt", "birth", "gestation",
               "join", "leave", "craft", "build", "destroyed", "tribe_log")
KIOSK_FOCUS = ("tame", "tame_lost", "death", "kill_player", "kill_tame", "birth", "destroyed")
KIOSK_LAYOUTS = ("auto", "single", "split")
KIOSK_DEFAULTS = {"news": {t: t != "leave" for t in KIOSK_TYPES}, "ticker": {t: True for t in KIOSK_TYPES},
                  "focus": {t: t in KIOSK_FOCUS for t in KIOSK_TYPES},
                  "facts": True, "autozoom": True, "story_secs": 9, "sound": False, "volume": 60, "fx": True,
                  "layout": "auto", "focus_secs": 150, "only_active": False}


def clean_kiosk(data, base=None):
    """Merge a kiosk settings update over the current settings, dropping anything unknown."""
    out = json.loads(json.dumps(base or KIOSK_DEFAULTS))
    if not isinstance(data, dict):
        raise ValueError("kiosk settings must be an object")
    out.setdefault("focus", dict(KIOSK_DEFAULTS["focus"]))
    for k in ("layout", "focus_secs", "only_active"):
        out.setdefault(k, KIOSK_DEFAULTS[k])
    for group in ("news", "ticker", "focus"):
        for t, on in (data.get(group) or {}).items():
            if t in KIOSK_TYPES and isinstance(on, bool):
                out[group][t] = on
    if data.get("layout") in KIOSK_LAYOUTS:
        out["layout"] = data["layout"]
    if _num(data.get("focus_secs"), 30, 900):
        out["focus_secs"] = int(data["focus_secs"])
    for k in ("facts", "autozoom", "sound", "fx", "only_active"):
        if isinstance(data.get(k), bool):
            out[k] = data[k]
    if _num(data.get("story_secs"), 3, 60):
        out["story_secs"] = int(data["story_secs"])
    if _num(data.get("volume"), 0, 100):
        out["volume"] = int(data["volume"])
    return out


PAGE_TABS = ("overview", "map", "resources", "dinos", "breeding", "daily", "server", "tribes", "players",
             "awards", "tames", "crafting", "feed", "history", "kiosk", "kiosksetup")


def clean_tabs(data, base=None):
    """Which page tabs LAN and outside visitors see; Admin is never shown outside the LAN."""
    out = {aud: {t: True for t in PAGE_TABS} for aud in ("lan", "public")}
    for aud, tabs in list((base or {}).items()) + list((data or {}).items()):
        if aud in out and isinstance(tabs, dict):
            out[aud].update({t: v for t, v in tabs.items() if t in PAGE_TABS and isinstance(v, bool)})
    for aud in out:
        out[aud]["overview"] = True
    return out


HISTORY_TYPES = ("join", "leave", "tame", "tame_lost", "death", "kill", "tribe_log", "craft",
                 "build", "destroyed", "birth", "gestation", "start")
STATUS_STALE = 120     # seconds without an agent heartbeat before a server counts as not reporting
NAME_RE = re.compile(r"^[^\x00-\x1f<>]{0,40}$")


def clean_servers(data, base, known):
    """Admin choices: display names, cluster overrides (missing = use the detected ClusterId) and the kiosk server."""
    if not isinstance(data, dict):
        raise ValueError("server settings must be an object")
    out = {"names": dict(base.get("names") or {}), "clusters": dict(base.get("clusters") or {}),
           "kiosk": base.get("kiosk") or ""}
    for group in ("names", "clusters"):
        for inst, value in (data.get(group) or {}).items():
            if inst not in known:
                continue
            if value is None:
                out[group].pop(inst, None)
            elif isinstance(value, str) and NAME_RE.match(value.strip()):
                out[group][inst] = value.strip()
            else:
                raise ValueError("bad %s value for %s" % (group[:-1], inst))
    out["tabs"] = clean_tabs(data.get("tabs"), base.get("tabs"))
    out["public_page"] = base.get("public_page", True)
    if isinstance(data.get("public_page"), bool):
        out["public_page"] = data["public_page"]
    if "kiosk" in data:
        if data["kiosk"] not in ("", *known):
            raise ValueError("unknown kiosk server")
        out["kiosk"] = data["kiosk"]
    return out


def servers_view(store, status, live, maps=MAPS):
    """Every server with its cluster, as the page header and admin page need it (nothing secret)."""
    cfg = store.setting("servers", {}) or {}
    last = store.last_events()
    now = time.time()
    out = []
    for inst in sorted(last):
        st = status.get(inst) or {}
        detected = st.get("cluster") or ""
        cluster = (cfg.get("clusters") or {}).get(inst, detected)
        mapname = st.get("map") or ""
        title = (maps.get(mapname) or {}).get("title") or re.sub(r"_WP$", "", mapname).replace("_", " ")
        lv = live_view(live.get(inst))
        heartbeat = st.get("recv")
        if heartbeat:
            reporting = "ok" if now - heartbeat <= STATUS_STALE else "stale"
        else:
            reporting = "ok" if last[inst] and now - last[inst] <= 1800 else "unknown"
        out.append({"instance": inst, "name": (cfg.get("names") or {}).get(inst) or title or inst,
                    "map": mapname, "cluster": cluster, "detected_cluster": detected,
                    "cluster_set": inst in (cfg.get("clusters") or {}), "reporting": reporting,
                    "heartbeat": heartbeat, "last_event": last[inst], "running": st.get("running"),
                    "players": len(lv["players"]) if lv and lv.get("players") is not None else None})
    return {"servers": out, "kiosk": cfg.get("kiosk") or "", "tabs": clean_tabs(None, cfg.get("tabs")),
            "public_page": cfg.get("public_page", True)}


WALL_TYPES = ("join", "tame", "tame_lost", "death", "kill", "birth", "gestation", "build", "destroyed", "tribe_log")


def wall_view(store, status, live, maps=MAPS, geo=None, override=None):
    """One compact tile per server for the split-screen kiosk: map, who is online and the latest news."""
    view = servers_view(store, status, live, maps)
    now = time.time()
    for srv in view["servers"]:
        inst = srv["instance"]
        lv = live_view(live.get(inst))
        mapname = (live.get(inst) or {}).get("map") or srv["map"] or (store.latest(inst, "pos") or {}).get("map")
        c = map_cal(mapname, maps, (geo or {}).get(mapname) or (live.get(inst) or {}).get("geo"),
                    override) if mapname else None
        players = []
        if lv and lv.get("players") is not None:
            for p in lv["players"]:
                q = {k: p[k] for k in ("name", "tribe", "zone", "riding", "dead") if p.get(k)}
                if c and "min" in c and p.get("x") is not None:
                    span = c["max"] - c["min"]
                    q.update(fx=round((p["x"] - c["min"]) / span, 4), fy=round((p["y"] - c["ymin"]) / span, 4))
                players.append(q)
        else:
            t, roster = store.roster(inst)
            if t and now - t < 900:
                players = [{"name": p.get("name")} for p in roster.get("players", []) if p.get("online")]
        perf = store.latest(inst, "perf") or {}
        day = store.history([inst], ["tame", "death", "kill", "birth"], since=now - 86400, limit=2000)
        srv.update(map=mapname or "", title=(c or {}).get("title") or srv["name"], image=(c or {}).get("image"),
                   online=players, fps=perf.get("fps") if now - perf.get("t", 0) < 900 else None,
                   day_time=(lv or {}).get("day_time"), weather=(lv or {}).get("weather"),
                   today={"tames": sum(e["type"] == "tame" for e in day),
                          "deaths": sum(e["type"] == "death" or (e["type"] == "kill" and
                                        (e.get("victim") or {}).get("kind") == "player") for e in day),
                          "births": sum(e["type"] == "birth" for e in day)},
                   feed=store.history([inst], WALL_TYPES, limit=8))
    return view


def server_alerts(view, status, mods):
    alerts = []
    for s in view["servers"]:
        st = status.get(s["instance"]) or {}
        if s["reporting"] == "stale":
            alerts.append(("critical", s["instance"], "The agent has not reported for %s." % _age(s["heartbeat"])))
        elif s["reporting"] == "unknown":
            alerts.append(("warning", s["instance"], "No heartbeat yet – update the agent on this server to 1.6."))
        if st and st.get("running") is False:
            alerts.append(("critical", s["instance"], "The ARK server process is not running."))
        age = st.get("plugin_age")
        if st.get("running") and age is not None and age > 60:
            alerts.append(("warning", s["instance"], "LivePositions stopped writing live data %s ago." % _age(time.time() - age)))
        for m in st.get("mods") or []:
            info = mods.get(m["id"]) or {}
            if m.get("active") and not m.get("file"):
                alerts.append(("warning", s["instance"], "Mod %s is enabled but not downloaded yet." % m["id"]))
            elif m.get("file") and info.get("latest_file") and int(info["latest_file"]) > int(m["file"]):
                alerts.append(("info", s["instance"], "Update available for %s." % (info.get("name") or m.get("name"))))
    return [{"level": lv, "instance": i, "text": t} for lv, i, t in alerts]


def _age(t):
    s = max(0, int(time.time() - (t or 0)))
    return "%d min" % (s // 60) if s < 5400 else "%d h" % (s // 3600) if s < 172800 else "%d days" % (s // 86400)


def history_csv(rows, names):
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time_utc", "server", "type", "player", "tribe", "subject", "level", "details"])
    for e in rows:
        v, k = e.get("victim") or {}, e.get("killer") or {}
        player = e.get("player") or e.get("name") or (v.get("name") if v.get("kind") == "player" else "") or ""
        subject = (e.get("dino") or e.get("species") or e.get("item") or e.get("structure")
                   or v.get("name") or v.get("species") or "")
        details = e.get("text") or e.get("killer_label") or (k if isinstance(k, str) else "") or e.get("cause") or ""
        if e["type"] == "craft":
            details = "x%s" % (e.get("qty") or 1)
        row = [datetime.utcfromtimestamp(e["t"]).strftime("%Y-%m-%d %H:%M:%S"),
               names.get(e["instance"], e["instance"]), e["type"], player, e.get("tribe") or v.get("tribe") or "",
               subject, e.get("level") or v.get("level") or "", details]
        w.writerow([("'" + c) if isinstance(c, str) and c[:1] in "=+-@" else c for c in row])
    return buf.getvalue().encode("utf-8-sig")


class ModCheck:
    """Latest CurseForge file per mod, refreshed every few hours when the server has a curseforge_key."""
    API = "https://api.curseforge.com/v1/mods/"

    def __init__(self, path, key, every=6 * 3600):
        self.path, self.key, self.every = path, key, every
        self.data = load_json(path)
        self.lock = threading.Lock()
        self.wanted = set()

    def get(self):
        with self.lock:
            return dict(self.data)

    def want(self, ids):
        new = {str(i) for i in ids if str(i).isdecimal()} - self.wanted
        if new and self.key:
            self.wanted |= new
            threading.Thread(target=self.refresh, args=(new,), daemon=True).start()

    def refresh(self, ids=None):
        for mod_id in sorted(ids or self.wanted):
            with self.lock:
                if time.time() - (self.data.get(mod_id) or {}).get("checked", 0) < self.every:
                    continue
            try:
                req = urllib.request.Request(self.API + mod_id, headers={"x-api-key": self.key, "Accept": "application/json",
                                                                         "User-Agent": WIKI_UA})
                with urllib.request.urlopen(req, timeout=20) as r:
                    d = json.loads(r.read())["data"]
                files = {f["id"]: f for f in d.get("latestFiles") or []}
                main = files.get(d.get("mainFileId")) or max(files.values(), key=lambda f: f.get("fileDate", ""), default={})
                info = {"checked": int(time.time()), "name": d.get("name"), "url": (d.get("links") or {}).get("websiteUrl"),
                        "latest_file": str(main.get("id") or d.get("mainFileId") or ""),
                        "latest_name": main.get("displayName"), "latest_date": main.get("fileDate"),
                        "downloads": d.get("downloadCount")}
            except (OSError, ValueError, KeyError, TypeError) as exc:
                info = dict(self.data.get(mod_id) or {}, checked=int(time.time()), error=str(exc)[:200])
            with self.lock:
                self.data[mod_id] = info
                save_json(self.path, self.data)

    def loop(self):
        while True:
            time.sleep(1800)
            if self.key and self.wanted:
                self.refresh()


def live_view(live):
    if not live or time.time() - live["recv"] > LIVE_FRESH:
        return None
    return {k: live[k] for k in ("t", "interval", "players", "day_time", "weather", "breeding") if k in live}


def tribe_event(e, tribe, members, plat2char=None):
    """Does this event belong to the tribe (its own tames, deaths, crafts, tribe log, members' joins)?"""
    if e.get("type") == "start":
        return True
    tf, who, p2c = tribe.casefold(), {m.casefold() for m in members}, plat2char or {}
    for obj in (e, e.get("victim"), e.get("killer")):
        if isinstance(obj, dict) and str(obj.get("tribe") or "").casefold() == tf:
            return True
    names = [e.get("player"), e.get("name")]
    for k in ("victim", "killer"):
        if isinstance(e.get(k), dict) and e[k].get("kind") == "player":
            names.append(e[k].get("name"))
    return any(isinstance(n, str) and p2c.get(n, n).casefold() in who for n in names)


def known_tribes(store):
    """Tribes from every server's roster: {name: {instances, members (character and platform names), dinos}}."""
    out = {}
    for inst in store.instances():
        _, roster = store.roster(inst)
        char2plat = {p["character"]: p["platform"] for p in roster.get("players", [])
                     if p.get("platform") and p.get("character")}
        for tr in roster.get("tribes", []):
            if not tr.get("name"):
                continue
            t = out.setdefault(tr["name"], {"instances": [], "members": set(), "characters": set(),
                                            "member_instances": {}, "aliases": {}, "dinos": 0})
            t["instances"].append(inst)
            for m in tr.get("members") or []:
                t["characters"].add(m)
                t["members"].update((m, char2plat.get(m, m)))
                t["member_instances"].setdefault(m.casefold(), []).append(inst)
                if char2plat.get(m):
                    t["aliases"].setdefault(m.casefold(), set()).add(char2plat[m])
                t["aliases"].setdefault(m.casefold(), set()).add(m)
            t["dinos"] += tr.get("dinos") or 0
    return out


FEED_SECTION = {"craft": "crafting", "death": "deaths", "tame_lost": "deaths", "kill": "deaths", "tame": "dinos",
                "birth": "breeding", "gestation": "breeding"}
OVERLAY_TRIBE_SECTION = {"profile": "overview", "map": "map", "tame": "dinos", "taming": "dinos", "birth": "breeding",
                         "breeding": "breeding", "death": "deaths", "kill": "deaths", "join": "overview",
                         "craft": "crafting", "server": "server"}
OVERLAY_EVENT_FEATURE = {"tame": "tame", "tame_lost": "death", "tame_starved": "death", "death": "death",
                         "kill": "kill", "birth": "birth", "gestation": "birth", "join": "join", "leave": "join",
                         "craft": "craft", "build": "server", "destroyed": "server", "tribe_log": "server"}
SERVER_FIELDS = ("dinos_now", "structures_now", "fps", "frame_ms", "spikes", "saves", "save_avg", "save_max")
PERF_SPIKE_THRESHOLD_MS = 1000


def overlay_event_for_member(event, names):
    """Keep only events with an explicit actor or player victim matching this member."""
    candidates = [event.get("player"), event.get("name")]
    for key in ("killer", "victim"):
        actor = event.get(key)
        if isinstance(actor, dict) and actor.get("kind") == "player":
            candidates.append(actor.get("name"))
    return any(isinstance(name, str) and name.casefold() in names for name in candidates)


def member_overlay_view(res, member, aliases, features, instance, tribe):
    """Return personal overlay data and only explicitly allowed, tribe-filtered breeding data."""
    names = {str(name).casefold() for name in aliases if name}
    names.add(member.casefold())
    allowed = set(features)
    feed = [event for event in res.get("feed", [])
            if OVERLAY_EVENT_FEATURE.get(event.get("type")) in allowed and overlay_event_for_member(event, names)]
    live_names = {str(p.get("name") or "").casefold() for p in (res.get("live") or {}).get("players") or []}
    online_names = {str(n).casefold() for n in (res.get("overview") or {}).get("online") or []}
    result = {"instance": instance, "member": member, "features": sorted(allowed), "feed": feed,
              "online": bool(names & (live_names | online_names))}
    if "profile" in allowed:
        result["profile"] = next((p for p in res.get("players", []) if p.get("name", "").casefold() == member.casefold()), None)
    if "map" in allowed:
        world = res.get("world") or {}
        live = (res.get("live") or {}).get("players") or []
        saved = world.get("players") or []
        position = next((p for p in live if str(p.get("name") or "").casefold() in names), None)
        is_live = position is not None
        position = position or next((p for p in saved if str(p.get("name") or "").casefold() in names), None)
        point = {k: position[k] for k in ("name", "x", "y", "t", "online") if position and k in position}
        if position and "online" not in point:
            point["online"] = is_live
        result["map"] = {"name": world.get("map"), "cal": world.get("cal"),
                         "position": point}
    if "breeding" in allowed:
        breeding = (res.get("live") or {}).get("breeding") or {}
        tribe_key = tribe.casefold()

        def tribe_breeding(key):
            return [{k: dino[k] for k in ("name", "species", "progress") if k in dino}
                    for dino in breeding.get(key, [])
                    if tribe_key and isinstance(dino, dict)
                    and str(dino.get("tribe") or "").casefold() == tribe_key]

        result["breeding"] = {"sampled": breeding.get("sampled"),
                              "babies": tribe_breeding("babies"),
                              "gestating": tribe_breeding("gestating")}
    if "taming" in allowed:
        taming = (res.get("live") or {}).get("taming") or []
        tribe_key = tribe.casefold()
        fields = ("id", "species", "level", "torpor", "max_torpor", "progress", "eta_seconds", "player")
        result["taming"] = [{k: dino[k] for k in fields if k in dino}
                            for dino in taming
                            if tribe_key and isinstance(dino, dict)
                            and str(dino.get("tribe") or "").casefold() == tribe_key]
    return result


def tribe_view(store, inst, res, tribe, members, sections):
    """Cut a (tribe-filtered) summary down to what this tribe's link may show: never other tribes' players,
    dinos, positions or discovery."""
    S, tf = set(sections), tribe.casefold()
    who = {m.casefold() for m in members}

    def mine(p):
        return str(p.get("tribe") or "").casefold() == tf or str(p.get("name") or "").casefold() in who

    def flive(lv):
        if not lv:
            return lv
        lv = dict(lv)
        if lv.get("players") is not None:
            lv["players"] = [p for p in lv["players"] if mine(p)]
        if "breeding" not in S:
            lv.pop("breeding", None)
        return lv

    res["tribes"] = [r for r in res["tribes"] if r["name"].casefold() == tf]
    res["players"] = [p for p in res["players"] if mine(p)]
    names = {p["name"] for p in res["players"]}
    res["player_details"] = {k: v for k, v in (res.get("player_details") or {}).items() if k in names}
    O = res["overview"]
    O.update(online=[n for n in O["online"] if n in names], tribes=1, players_known=len(names))
    if "server" not in S:
        O.update({k: None for k in SERVER_FIELDS})
        res.update(perf=[], saves=[], game=None,
                   health={"status": "unknown", "message": "", "age": None, "fps": None})
    res["live"] = flive(res.get("live"))
    W = res.get("world")
    if W and not S & {"map", "discovery", "resources", "kiosk"}:
        res["world"] = None
    elif W:
        W["players"] = [p for p in W["players"] if mine(p)]
        W["dinos"] = [d for d in W["dinos"] if str(d.get("tribe") or "").casefold() == tf]
        W["live"] = flive(W.get("live"))
        W["resources"] = store.tribe_resources(inst, W["map"], tribe) if "resources" in S else []
        if "deaths" not in S:
            W["kills"], W["death_trails"] = [], []
    if "dinos" not in S:
        res.update(species={}, tamed_species=[])
    if "deaths" not in S:
        res.update(death_by=[], lost_by=[], lost_species=[], dino_kills_by=[])
    if "crafting" not in S:
        res.update(crafted={}, unattributed_crafts=[], crafting_source=False)
    feed_on = S & {"overview", "history", "kiosk"}
    res["feed"] = [e for e in res["feed"] if feed_on and FEED_SECTION.get(e["type"], "overview") in S | {"overview"}]
    res["tribe"] = {"name": tribe, "sections": sorted(S), "members": sorted(names),
                    "collected": store.tribe_collected(inst, tribe) if "resources" in S else [],
                    "leaderboard": store.tribe_board(inst) if "leaderboard" in S else None}
    return res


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


def _version_tuple(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version):
        return ()
    return tuple(map(int, version.split(".")))


APP_RELEASES_URL = "https://github.com/DrMinken/Arkhimedes/releases/latest"
APP_RELEASE_API_URL = "https://api.github.com/repos/DrMinken/Arkhimedes/releases/latest"
APP_RELEASE_CHECK_SECONDS = 60 * 60
APP_RELEASE_FORCE_SECONDS = 60   # "Check for updates" may ask GitHub at most this often


def changelog_text():
    """CHANGELOG.md shipped inside the package (installs) or beside it (a git checkout)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "CHANGELOG.md"), os.path.join(os.path.dirname(here), "CHANGELOG.md")):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            continue
    return ""


def github_release_status(release, current=__version__):
    if not isinstance(release, dict):
        raise ValueError("GitHub release response is not an object")
    tag = release.get("tag_name")
    version = tag[1:] if isinstance(tag, str) and tag[:1].lower() == "v" else tag
    latest_parts = _version_tuple(version)
    current_parts = _version_tuple(current)
    if not latest_parts or not current_parts:
        raise ValueError("GitHub release tag or installed version is invalid")
    width = max(len(latest_parts), len(current_parts))
    latest_parts += (0,) * (width - len(latest_parts))
    current_parts += (0,) * (width - len(current_parts))
    return {"current": current, "latest": version, "tag": tag, "update_available": latest_parts > current_parts,
            "release_url": APP_RELEASES_URL}


def start_github_release_check(state, lock, force=False):
    now = time.time()
    wait = APP_RELEASE_FORCE_SECONDS if force else APP_RELEASE_CHECK_SECONDS
    with lock:
        if state["checking"] or (state["checked_at"] and now - state["checked_at"] < wait):
            return
        state["checking"] = True

    def check():
        try:
            request = urllib.request.Request(APP_RELEASE_API_URL, headers={
                "Accept": "application/vnd.github+json", "User-Agent": "Arkhimedes update checker"})
            with urllib.request.urlopen(request, timeout=5) as response:
                release = json.load(response)
            result = github_release_status(release)
            result["error"] = None
        except (OSError, ValueError, TypeError, KeyError) as exc:
            result = {"current": __version__, "latest": None, "update_available": None,
                      "release_url": APP_RELEASES_URL, "error": f"{exc.__class__.__name__}: {exc}"}
            print(f"GitHub release check failed: {result['error']}", file=sys.stderr, flush=True)
        with lock:
            state.update(result, checked_at=time.time(), checking=False)

    threading.Thread(target=check, daemon=True).start()


UPDATE_LOOP_SECONDS = 600
ARK_AUTO_RETRY = 6 * 3600   # don't retry an automatic ARK update for the same build more often than this


def update_settings(store):
    raw = store.setting("updates", {}) or {}
    ark = raw.get("ark_auto") if isinstance(raw.get("ark_auto"), dict) else {}
    return {"app_auto": bool(raw.get("app_auto")), "ark_auto": {str(k): True for k, v in ark.items() if v}}


def ark_auto_due(inst, game, st, players, tried, now=None):
    """True when an automatic ARK update may be queued: newer build, ARK running, agent able, nobody online."""
    now = now or time.time()
    target = (game or {}).get("latest") or (game or {}).get("latest_version")
    if not (game and game.get("update") and target):
        return None
    if not st or now - (st.get("recv") or 0) > STATUS_STALE or not st.get("can_update") or not st.get("running"):
        return None
    if players != 0:  # None means unknown: never update then
        return None
    res = st.get("result") or {}
    if res.get("id") and res.get("ok") is None and now - (res.get("t") or 0) < 1800:
        return None
    last = tried.get(inst) or {}
    if last.get("target") == target and now - last.get("t", 0) < ARK_AUTO_RETRY:
        return None
    return target


def app_auto_due(settings, release, last):
    """Version to install automatically, or None. A failed or rolled back version is not retried automatically."""
    if not settings.get("app_auto") or not release.get("update_available") or not release.get("tag"):
        return None
    if last and last.get("target") == release.get("latest") and last.get("state") in ("running", "failed", "rolled_back"):
        return None
    return release.get("latest")


def queue_command(srv, inst, op, track=True, **extra):
    cid = "%s%d" % (op[0], time.time() * 1000)
    with srv.status_lock:
        srv.commands.setdefault(inst, []).append({"id": cid, "op": op, **extra})
        st = srv.status.get(inst)
        if st is not None and track:
            st["result"] = {"id": cid, "ok": None, "msg": "waiting for the agent (up to 30 s)", "t": int(time.time())}
    return cid


def start_app_update(srv, version, tag):
    from . import selfupdate

    def work():
        try:
            selfupdate.start(tag, version, srv.health_url)
        except Exception as exc:  # noqa: BLE001 - written to the status file for the admin page
            print("Arkhimedes self-update failed: %s" % exc, file=sys.stderr, flush=True)
    threading.Thread(target=work, daemon=True).start()


def update_loop(srv):
    """Every 10 minutes: refresh the release check and run the automatic updates the admin switched on."""
    from . import selfupdate
    tried = {}
    while True:
        time.sleep(UPDATE_LOOP_SECONDS)
        try:
            settings = update_settings(srv.store)
            start_github_release_check(srv.app_release, srv.app_release_lock)
            with srv.app_release_lock:
                release = dict(srv.app_release)
            version = app_auto_due(settings, release, selfupdate.read_status())
            if version and not selfupdate.unavailable():
                print("Installing Arkhimedes v%s automatically" % version, flush=True)
                start_app_update(srv, version, release["tag"])
            for inst in (srv.store.setting("network", {}) or {}).get("upnp_keep", {}):
                if upnp_keep_due(srv.status.get(inst), last=tried.get("upnp:" + inst, 0)):
                    tried["upnp:" + inst] = time.time()
                    print("Re-opening the game port of %s with UPnP" % inst, flush=True)
                    queue_command(srv, inst, "upnp_open", track=False)
            if settings["ark_auto"]:
                view = servers_view(srv.store, srv.status, srv.live, srv.maps)
                players = {s["instance"]: s.get("players") for s in view["servers"]}
                for inst in settings["ark_auto"]:
                    target = ark_auto_due(inst, game_status(srv.store.latest(inst, "gamever")), srv.status.get(inst),
                                          players.get(inst), tried)
                    if target:
                        tried[inst] = {"target": target, "t": time.time()}
                        print("Queued automatic ARK update for %s" % inst, flush=True)
                        queue_command(srv, inst, "ark_update", force=False)
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            print("update loop: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)


UPNP_RETRY = 3600


def clean_net(net):
    """Keep only the expected fields of an agent's network check."""
    if not isinstance(net, dict):
        return None
    txt = lambda v, n=64: str(v)[:n] if v is not None else None  # noqa: E731
    port = lambda v: int(v) if isinstance(v, int) and 0 < v < 65536 else None  # noqa: E731
    act = net.get("action") if isinstance(net.get("action"), dict) else None
    return {"t": int(net["t"]) if _num(net.get("t"), 0, 4e9) else None, "game_port": port(net.get("game_port")),
            "rcon_port": port(net.get("rcon_port")), "running": bool(net.get("running")),
            "listening": bool(net.get("listening")), "lan_ip": txt(net.get("lan_ip"), 45),
            "public_ip": txt(net.get("public_ip"), 45), "wan_ip": txt(net.get("wan_ip"), 45),
            "router": txt(net.get("router"), 80), "upnp": bool(net.get("upnp")),
            "nat": net.get("nat") if net.get("nat") in ("cgnat", "double_nat") else None,
            "forwarded": bool(net.get("forwarded")), "rcon_exposed": bool(net.get("rcon_exposed")),
            "mappings": [{"port": port(m.get("port")), "proto": txt(m.get("proto"), 4), "to_port": port(m.get("to_port")),
                          "desc": txt(m.get("desc"), 80)} for m in (net.get("mappings") or [])[:20] if isinstance(m, dict)],
            "errors": [txt(e, 200) for e in (net.get("errors") or [])[:5]],
            "action": {"op": txt(act.get("op"), 20), "ok": bool(act.get("ok")), "msg": txt(act.get("msg"), 300),
                       "t": int(act["t"]) if _num(act.get("t"), 0, 4e9) else None} if act else None}


def upnp_keep_due(st, now=None, last=0):
    """Re-open the game port with UPnP when the admin asked to keep it open and the router lost it."""
    now = now or time.time()
    net = (st or {}).get("net") or {}
    if not st or now - (st.get("recv") or 0) > STATUS_STALE or not net.get("upnp") or not net.get("listening"):
        return False
    return not net.get("forwarded") and now - last > UPNP_RETRY


def game_status(ev):
    """Installed vs newest ARK server build as reported by the agent's hourly check."""
    if not ev:
        return None
    build, latest = str(ev.get("build") or ""), str(ev.get("latest") or "")
    newer = build.isdigit() and latest.isdigit() and int(latest) > int(build)
    version_parts = _version_tuple(ev.get("version"))
    newer = newer or bool(version_parts and _version_tuple(ev.get("latest_version")) > version_parts)
    notes_version = ev.get("latest_version") if newer else ev.get("version")
    notes_url = patch_notes.link(notes_version, ev.get("notes_heading"))
    return {"version": ev.get("version"), "build": build or None, "installed": ev.get("installed"),
            "latest": latest or None, "latest_version": ev.get("latest_version") if newer else None,
            "released": ev.get("released"), "checked": ev.get("t"), "update": newer,
            "patch_notes": {"version": notes_version if notes_url else None, "url": notes_url or patch_notes.TOPIC}}


def summary(store, inst, hours=24, maps=MAPS, live=None, geo=None, override=None, tribe=None, members=()):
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
    if tribe:
        ev = [e for e in ev if tribe_event(e, tribe, members, plat2char)]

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
    spikes = sum(1 for p in perf if (p.get("gtmax") or 0) > PERF_SPIKE_THRESHOLD_MS)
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
        "health": health, "daily": daily, "live": live_view(live),
        "overview": {"online": sorted(online), "players_known": len([p for p in player_rows if p["sessions"] or p["deaths"] or p["kills"]]),
                     "tribes": len(tribe_rows), "tames": sum(tamed_species.values()),
                     "tames_lost": sum(lost_species.values()), "deaths": sum(death_by.values()),
                     "dinos_now": perf[-1]["npc"] if perf else None,
                     "structures_now": perf[-1].get("structures") if perf else None,
                     "fps": perf[-1]["fps"] if perf else None, "frame_ms": perf[-1]["gt"] if perf else None,
                     "spikes": spikes, "spike_threshold_ms": PERF_SPIKE_THRESHOLD_MS, "saves": len(saves),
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

    def _locked(self):
        """Too many wrong keys, passwords or tribe links from this address in the last 10 minutes."""
        now, fails = time.time(), self.server.key_fails
        recent = [t for t in fails.get(str(self._ip()), []) if now - t < KEY_LOCKOUT]
        fails[str(self._ip())] = recent
        return len(recent) >= KEY_MAX_FAILS

    def _fail(self):
        self.server.key_fails.setdefault(str(self._ip()), []).append(time.time())

    def _key_ok(self):
        """Shared key check (agents, installer, scripts), with a lockout after repeated wrong keys."""
        if self._locked():
            return False
        if hmac.compare_digest(self.headers.get("X-Stats-Key", ""), self.server.key):
            return True
        self._fail()
        return False

    def _session_user(self):
        return self.server.accounts.session(self.headers.get("X-Arkhimedes-Session", ""))

    def _who(self):
        """(name, owner, permissions) for a logged-in admin or the shared key, else None."""
        user = self._session_user()
        if user:
            owner, perms = self.server.accounts.access(user)
            return user, owner, perms
        if self.headers.get("X-Stats-Key") and self._key_ok():
            return "shared key", True, set(PERMS)
        return None

    def _can(self, *perms):
        who = self._who()
        return bool(who) and (who[1] or all(p in who[2] for p in perms))

    def _page_open(self):
        """Visitors from outside see the normal page unless the admin made it private (tribe links still work)."""
        return self._allowed() or (self.server.store.setting("servers", {}) or {}).get("public_page", True) \
            or bool(self._session_user())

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
        if u.path == "/api/overlay" and q.get("member", [""])[0]:
            return self._member_overlay(q, q["member"][0])
        if u.path.startswith("/api/") and q.get("t", [""])[0]:
            return self._tribe_get(u.path, q, q["t"][0])
        if u.path == "/api/auth":
            user = self._session_user()
            owner, perms = self.server.accounts.access(user)
            return self._send(200, {"admin": self.server.accounts.has_admin(), "user": user, "owner": owner,
                                    "perms": sorted(perms), "lan": self._allowed()})
        if u.path.startswith("/api/") and u.path != "/api/species" and not self._page_open():
            if u.path == "/api/servers":
                return self._send(200, {"servers": [], "private": True, "audience": "public", "tabs": {}, "kiosk": ""})
            return self._send(403, {"error": "this page is private - ask the admin for your tribe link"})
        if u.path == "/survivor.bin":
            with open(os.path.join(HERE, "survivor.bin"), "rb") as fh:
                return self._send(200, fh.read(), "application/octet-stream", cache=True)
        if u.path in ("/", "/overlay"):
            if u.path == "/overlay" and q.get("tribe") and not q.get("member"):
                return self._send(403, "Use your member-specific overlay link from the tribe admin.\n",
                                  "text/plain; charset=utf-8")
            if u.path == "/overlay" and not q.get("member") and not self._allowed():
                return self._send(403, "The unrestricted OBS overlay is available on the local network. Tribe members need a personal overlay link.\n",
                                  "text/plain; charset=utf-8")
            with open(os.path.join(HERE, "page.html"), "rb") as fh:
                page = fh.read().replace(b"__ARKHIMEDES_VERSION__", __version__.encode())
                if u.path == "/overlay":
                    page = page.replace(b'<html lang="en">', b'<html lang="en" class="overlay">', 1)
                    page = page.replace(b"<body>", b'<body class="overlay">', 1)
                return self._send(200, page, "text/html; charset=utf-8")
        if u.path == "/api/changelog":
            return self._send(200, {"version": __version__, "text": changelog_text()})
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
        if u.path == "/api/servers":
            view = servers_view(self.server.store, self.server.status, self.server.live, self.server.maps)
            aud = "lan" if self._allowed() else "public"
            view.update(audience=aud, tabs=view["tabs"][aud])
            return self._send(200, view)
        if u.path == "/api/wall":
            if not self._tab_on("kiosk"):
                return self._send(403, {"error": "the kiosk is turned off for this network"})
            return self._send(200, wall_view(self.server.store, self.server.status, self.server.live,
                                             self.server.maps, self.server.geo, self.server.map_override))
        if u.path == "/api/history":
            if not self._tab_on("history"):
                return self._send(403, {"error": "history is turned off for this network"})
            return self._history(q)
        if u.path in ("/api/admin", "/api/console"):
            if not self._allowed() or not self._who():
                return self._send(403, {"error": "forbidden"})
            if u.path == "/api/console" and not self._can("console"):
                return self._send(403, {"error": "your admin account does not have access to this"})
            if u.path == "/api/console":
                after = int(q.get("after", ["0"])[0] or 0)
                lines = [ln for ln in self.server.console.get(q.get("instance", [""])[0], ()) if ln[0] > after]
                return self._send(200, {"lines": lines[-1000:]})
            return self._send(200, self._admin())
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
            data = self.server.map_images.get(os.path.basename(u.path))
            if data:
                return self._send(200, data, image_type(data), cache=True)
        return self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/api/auth/"):
            return self._auth_post(path)
        if path not in ("/api/ingest", "/api/pins", "/api/live", "/api/kiosk", "/api/status",
                        "/api/admin/servers", "/api/admin/restart", "/api/admin/tribes", "/api/admin/updates", "/api/admin/network"):
            return self._send(404, {"error": "not found"})
        # agents only with the shared key and from the allow list; the admin page only from the allow list;
        # pins and kiosk settings can be edited by a logged-in admin from anywhere the page is visible
        if path in ("/api/ingest", "/api/live", "/api/status"):
            if not self._allowed() or not self._key_ok():
                return self._send(403, {"error": "forbidden"})
        else:
            page_edit = path in ("/api/pins", "/api/kiosk")
            need = {"/api/pins": "pins", "/api/kiosk": "kiosk", "/api/admin/restart": "restart",
                    "/api/admin/tribes": "tribes", "/api/admin/updates": "updates",
                    "/api/admin/network": "network"}.get(path)
            if not (self._allowed() or (page_edit and self.server.public)) or not self._who():
                return self._send(403, {"error": "forbidden"})
            if not self._can(*filter(None, [need])):
                return self._send(403, {"error": "your admin account does not have access to this"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20_000_000:
            return self._send(413, {"error": "too large"})
        try:
            data = json.loads(self.rfile.read(n))
            if path == "/api/pins":
                return self._send(200, {"ok": True, "result": self.server.store.pin_edit(data)})
            if path == "/api/kiosk":
                return self._send(200, {"ok": True, "kiosk": self.server.store.kiosk_set(data)})
            if path == "/api/admin/servers":
                need = [p for p, keys in (("servers", ("names", "clusters", "kiosk")), ("tabs", ("tabs", "public_page")))
                        if any(k in data for k in keys)]
                if not self._can(*need):
                    return self._send(403, {"error": "your admin account does not have access to this"})
                known = self.server.store.last_events().keys()
                new = clean_servers(data, self.server.store.setting("servers", {}) or {}, set(known))
                self.server.store.setting_set("servers", new)
                return self._send(200, {"ok": True, **self._admin()})
            if path == "/api/admin/restart":
                return self._restart(str(data["instance"]))
            if path == "/api/admin/tribes":
                return self._tribe_admin(data)
            if path == "/api/admin/updates":
                return self._updates(data)
            if path == "/api/admin/network":
                return self._network(data)
            inst = str(data["instance"])[:64]
            if path == "/api/live":
                return self._send(200, {"ok": True, "trail": self._live(inst, data)})
            if path == "/api/status":
                return self._send(200, {"ok": True, "commands": self._status(inst, data)})
            added = self.server.store.ingest(inst, data.get("events") or [], data.get("roster"))
            if data.get("roster") is not None:
                self.server.tribes.sync_members(known_tribes(self.server.store))
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(400, {"error": str(exc)})
        return self._send(200, {"ok": True, "added": added})


    def _tab_on(self, tab):
        tabs = clean_tabs(None, (self.server.store.setting("servers", {}) or {}).get("tabs"))
        return tabs["lan" if self._allowed() else "public"].get(tab, True)

    def _history(self, q, who=None, allowed=None):
        arg = lambda k, d="": q.get(k, [d])[0]  # noqa: E731
        known = set(self.server.store.last_events()) if allowed is None else set(allowed)
        insts = [i for i in arg("instance").split(",") if i in known]
        if not insts:
            return self._send(404, {"error": "unknown instance"})
        csv_out = arg("format") == "csv"
        try:
            since, until = int(arg("from", "0") or 0), int(arg("to", "0") or 0)
            before = arg("before").split(":", 1) if arg("before") else None
            if before:
                before = (int(before[0]), before[1])
            limit = min(50000 if csv_out else 200, max(1, int(arg("limit", "100") or 100)))
        except ValueError:
            return self._send(400, {"error": "bad filter"})
        rows = self.server.store.history(insts, [t for t in arg("type").split(",") if t], arg("q")[:80],
                                         arg("player")[:64], since, until, before, limit, who)
        if csv_out:
            names = {s["instance"]: s["name"] for s in
                     servers_view(self.server.store, self.server.status, self.server.live, self.server.maps)["servers"]}
            body = history_csv(rows, names)
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="arkhimedes-history.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return None
        return self._send(200, {"events": rows, "more": len(rows) == limit})

    def _status(self, inst, data):
        st = data.get("status") if isinstance(data.get("status"), dict) else {}
        txt = lambda v, n=120: str(v)[:n] if v is not None else None  # noqa: E731
        mods = []
        for m in (st.get("mods") or [])[:200]:
            if isinstance(m, dict) and str(m.get("id", "")).isdecimal():
                mods.append({"id": str(m["id"]), "file": txt(m.get("file"), 20) if str(m.get("file") or "").isdecimal() else None,
                             "name": txt(m.get("name"), 80), "active": bool(m.get("active")),
                             "installed": int(m["installed"]) if _num(m.get("installed")) else None})
        prev = self.server.status.get(inst) or {}
        clean = {"recv": time.time(), "version": txt(st.get("version"), 20), "host": txt(st.get("host"), 64),
                 "running": bool(st.get("running")), "cluster": txt(st.get("cluster") or "", 64),
                 "session": txt(st.get("session")), "map": txt(st.get("map"), 64),
                 "plugin_age": st.get("plugin_age") if _num(st.get("plugin_age")) else None,
                 "can_restart": bool(st.get("can_restart")), "can_update": bool(st.get("can_update")),
                 "mods": mods, "result": prev.get("result"), "net": clean_net(st.get("net")) or prev.get("net")}
        res = data.get("result")
        if isinstance(res, dict) and res.get("id"):
            clean["result"] = {"id": txt(res["id"], 40), "ok": res.get("ok") if isinstance(res.get("ok"), bool) else None,
                               "msg": txt(res.get("msg"), 400), "t": int(res["t"]) if _num(res.get("t")) else int(time.time())}
        with self.server.status_lock:
            self.server.status[inst] = clean
            buf = self.server.console.setdefault(inst, collections.deque(maxlen=1000))
            for line in (data.get("console") or [])[-400:]:
                if isinstance(line, str):
                    self.server.console_seq[0] += 1
                    buf.append([self.server.console_seq[0], int(time.time()), line[:600]])
            commands = self.server.commands.pop(inst, [])
            snapshot = dict(self.server.status)
        self.server.store.setting_set("status", snapshot)
        self.server.mods.want(m["id"] for m in mods)
        return commands

    def _command(self, inst, op, flag, missing, **extra):
        st = self.server.status.get(inst)
        if not st or time.time() - st["recv"] > STATUS_STALE:
            return self._send(409, {"error": "this server's agent is not reporting"})
        if not st.get(flag):
            return self._send(409, {"error": missing})
        if (st.get("result") or {}).get("ok") is None and (st.get("result") or {}).get("id") \
                and time.time() - (st["result"].get("t") or 0) < 900:
            return self._send(409, {"error": "a restart or update is already in progress"})
        return self._send(200, {"ok": True, "id": queue_command(self.server, inst, op, **extra)})

    def _restart(self, inst):
        return self._command(inst, "restart", "can_restart",
                             "restart is not enabled - set restart_command in the agent config")

    def _network(self, data):
        inst, op = str(data.get("instance") or ""), data.get("op")
        if op not in ("check", "upnp_open", "upnp_close"):
            return self._send(400, {"error": "unknown action"})
        st = self.server.status.get(inst)
        if not st or time.time() - st["recv"] > STATUS_STALE:
            return self._send(409, {"error": "this server's agent is not reporting"})
        if op != "check":
            cfg = self.server.store.setting("network", {}) or {}
            keep = cfg.setdefault("upnp_keep", {})
            if op == "upnp_open":
                keep[inst] = True
            else:
                keep.pop(inst, None)
            self.server.store.setting_set("network", cfg)
        queue_command(self.server, inst, "netcheck" if op == "check" else op, track=False)
        return self._send(200, {"ok": True})

    def _updates(self, data):
        from . import selfupdate
        op = data.get("op")
        settings = update_settings(self.server.store)
        if op == "app_auto":
            settings["app_auto"] = bool(data.get("on"))
        elif op == "ark_auto":
            inst = str(data.get("instance") or "")
            if inst not in self.server.store.last_events():
                return self._send(404, {"error": "unknown server"})
            if data.get("on"):
                settings["ark_auto"][inst] = True
            else:
                settings["ark_auto"].pop(inst, None)
        elif op == "ark_update":
            return self._command(str(data.get("instance") or ""), "ark_update", "can_update",
                                 "ARK updates are not enabled - set start_command in the agent config",
                                 force=bool(data.get("force")))
        elif op == "app_check":
            start_github_release_check(self.server.app_release, self.server.app_release_lock, force=True)
            return self._send(200, {"ok": True, **self._admin()})
        elif op == "app_update":
            why = selfupdate.unavailable()
            if why:
                return self._send(409, {"error": why})
            with self.server.app_release_lock:
                release = dict(self.server.app_release)
            if not release.get("update_available") or not release.get("tag"):
                return self._send(409, {"error": "no newer stable release is known yet"})
            last = selfupdate.read_status() or {}
            if last.get("state") == "running" and time.time() - (last.get("t") or 0) < 900:
                return self._send(409, {"error": "an update is already running"})
            start_app_update(self.server, release["latest"], release["tag"])
            return self._send(200, {"ok": True, **self._admin()})
        else:
            return self._send(400, {"error": "unknown op"})
        self.server.store.setting_set("updates", settings)
        return self._send(200, {"ok": True, **self._admin()})

    def _admin(self):
        view = servers_view(self.server.store, self.server.status, self.server.live, self.server.maps)
        mods = self.server.mods.get()
        details = {}
        for s in view["servers"]:
            st = dict(self.server.status.get(s["instance"]) or {})
            st["mods"] = [dict(m, **{k: v for k, v in (mods.get(m["id"]) or {}).items()
                                     if k in ("url", "latest_file", "latest_name", "latest_date", "checked", "error")},
                               title=(mods.get(m["id"]) or {}).get("name"),
                               update=bool(m.get("file") and (mods.get(m["id"]) or {}).get("latest_file")
                                           and int(mods[m["id"]]["latest_file"]) > int(m["file"])))
                         for m in st.get("mods") or []]
            st["console_lines"] = len(self.server.console.get(s["instance"], ()))
            st["game"] = game_status(self.server.store.latest(s["instance"], "gamever"))
            details[s["instance"]] = st
        who = self._who() or ("", False, set())
        start_github_release_check(self.server.app_release, self.server.app_release_lock)
        with self.server.app_release_lock:
            app_release = dict(self.server.app_release)
        from . import selfupdate
        app_release.update(auto=update_settings(self.server.store)["app_auto"], last=selfupdate.read_status(),
                           unavailable=selfupdate.unavailable())
        return {**view, "details": details, "alerts": server_alerts(view, self.server.status, mods),
                "app_release": app_release, "ark_auto": update_settings(self.server.store)["ark_auto"],
                "upnp_keep": (self.server.store.setting("network", {}) or {}).get("upnp_keep", {}),
                "curseforge": bool(self.server.mods.key), "now": time.time(),
                "me": {"user": who[0], "owner": who[1], "perms": sorted(who[2])}, "all_perms": list(PERMS),
                "users": self.server.accounts.listing() if who[1] else None,
                "tribes": self._tribes_admin() if who[1] or "tribes" in who[2] else None}

    def _tribes_admin(self):
        known, links = known_tribes(self.server.store), self.server.tribes
        links.sync_members(known)
        cfgs = links.all()
        out = []
        for n in sorted(set(known) | set(cfgs), key=str.casefold):
            k, c = known.get(n) or {}, cfgs.get(n) or {}
            out.append({"name": n, "servers": k.get("instances", []), "members": sorted(k.get("characters", ())),
                        "dinos": k.get("dinos"), "token": c.get("token"), "created": c.get("created"),
                        "sections": c.get("sections") or list(tribelinks.DEFAULT_SECTIONS),
                        "overlay_enabled": bool(c.get("overlay_enabled")),
                        "overlay_features": c.get("overlay_features") or [],
                        "overlay_members": sorted((dict(v) for v in (c.get("overlay_members") or {}).values()),
                                                  key=lambda m: m.get("name", "").casefold()),
                        "stats": links.stats(n)})
        return out

    def _tribe_admin(self, data):
        name, op, links = str(data.get("tribe") or ""), data.get("op"), self.server.tribes
        if name not in known_tribes(self.server.store) and name not in links.all():
            return self._send(404, {"error": "unknown tribe"})
        links.sync_members(known_tribes(self.server.store))
        if op == "link":
            links.link(name, new=bool(data.get("new")))
        elif op == "revoke":
            links.revoke(name)
        elif op == "sections":
            links.set_sections(name, data.get("sections"))
        elif op == "settings":
            links.configure_overlay(name, data.get("sections"), data.get("overlay_enabled"),
                                    data.get("overlay_features"), data.get("overlay_members"))
        elif op == "rotate_member":
            links.rotate_member(name, str(data.get("member") or ""))
        else:
            return self._send(400, {"error": "unknown op"})
        return self._send(200, {"ok": True, "tribes": self._tribes_admin()})

    def _member_overlay(self, q, token):
        if self._locked():
            return self._send(429, {"error": "too many wrong links - wait 10 minutes"})
        hit = self.server.tribes.find_member(token)
        if not hit:
            self._fail()
            return self._send(404, {"error": "this member overlay link is not valid"})
        tribe, record, enabled = hit
        if not enabled or not record.get("enabled"):
            return self._send(403, {"error": "this member overlay is disabled by the tribe admin"})
        info = known_tribes(self.server.store).get(tribe) or {}
        member = record["name"]
        key = member.casefold()
        instances = sorted(set(info.get("member_instances", {}).get(key, ())))
        if not instances:
            return self._send(404, {"error": "this member is no longer listed in the tribe"})
        instance = q.get("instance", [""])[0]
        if not instance:
            return self._send(200, {"member": member, "instances": instances})
        if instance not in instances:
            return self._send(404, {"error": "unknown server for this member"})
        cfg = self.server.tribes.get(tribe) or {}
        tribe_sections = set(cfg.get("sections") or tribelinks.DEFAULT_SECTIONS)
        features = [f for f in cfg.get("overlay_features") or ()
                    if tribe_sections and OVERLAY_TRIBE_SECTION.get(f) in tribe_sections]
        if not features:
            return self._send(403, {"error": "the tribe admin has not allowed any overlay features"})
        live = self.server.live.get(instance)
        mapname = (live or {}).get("map") or self.server.geo.get("_last", {}).get(instance)
        res = summary(self.server.store, instance, 24, self.server.maps, live,
                      self.server.geo.get(mapname), self.server.map_override,
                      tribe=tribe, members=info.get("members", ()))
        if "taming" in features and live is not None and res["live"] is not None:
            res["live"]["taming"] = live.get("taming", [])
        aliases = info.get("aliases", {}).get(key, {member})
        return self._send(200, member_overlay_view(res, member, aliases, features, instance, tribe))

    def _tribe_get(self, path, q, token):
        """Everything a secret tribe link can read: only that tribe, only the sections the admin allowed."""
        if self._locked():
            return self._send(429, {"error": "too many wrong links - wait 10 minutes"})
        links, store = self.server.tribes, self.server.store
        name = links.find(token)
        if not name:
            self._fail()
            return self._send(404, {"error": "this tribe link is not valid any more - ask the admin for a new one"})
        S = set((links.get(name) or {}).get("sections") or ())
        info = known_tribes(store).get(name) or {"instances": [], "members": set()}
        insts, members = info["instances"], info["members"]
        if path == "/api/servers":
            view = servers_view(store, self.server.status, self.server.live, self.server.maps)
            view["servers"] = [s for s in view["servers"] if s["instance"] in insts]
            view.update(audience="tribe", tabs=tribelinks.tabs_for(S), kiosk=insts[0] if insts else "",
                        tribe={"name": name, "sections": sorted(S)})
            return self._send(200, view)
        if path == "/api/kiosk" and "kiosk" in S:
            return self._send(200, store.kiosk())
        if path == "/api/history":
            if "history" not in S:
                return self._send(403, {"error": "history is not shared with this tribe"})
            return self._history(q, (name, members), insts)
        inst = q.get("instance", [""])[0]
        if path not in ("/api/summary", "/api/live", "/api/heat"):
            return self._send(403, {"error": "not available on a tribe link"})
        if inst not in insts:
            return self._send(404, {"error": "unknown instance"})
        live = self.server.live.get(inst)
        if path == "/api/summary":
            if q.get("view", [""])[0] == "1":
                links.count(name, str(self._ip()), self.headers.get("User-Agent", "")[:200])
            hours = min(168, max(1, int(q.get("hours", ["24"])[0] or 24)))
            mapname = (live or {}).get("map") or self.server.geo.get("_last", {}).get(inst)
            res = summary(store, inst, hours, self.server.maps, live, self.server.geo.get(mapname),
                          self.server.map_override, tribe=name, members=members)
            res["kiosk"] = store.kiosk()
            return self._send(200, tribe_view(store, inst, res, name, members, S))
        if path == "/api/live":
            lv = tribe_view(store, inst, {"tribes": [], "players": [], "overview": {"online": []}, "feed": [],
                                          "live": live_view(live)}, name, members, S | {"server"})["live"]
            return self._send(200, lv or {"players": None})
        if "discovery" not in S:
            return self._send(200, {"cell": HEAT_CELL, "cells": [], "players": []})
        days = int(q.get("days", ["0"])[0] or 0)
        player = q.get("player", [""])[0]
        return self._send(200, store.heat(inst, max(0, min(days, 3650)), [player] if player in members else members))

    def _auth_post(self, path):
        if not (self._allowed() or self.server.public):
            return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 10_000:
            return self._send(413, {"error": "too large"})
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self._send(400, {"error": "bad request"})
        acc = self.server.accounts
        user, pw = str(data.get("user") or "").strip(), str(data.get("password") or "")
        try:
            if path == "/api/auth/setup":
                if not self._allowed():
                    return self._send(403, {"error": "create the first admin from the local network"})
                if acc.has_admin():
                    return self._send(409, {"error": "an admin already exists - log in instead"})
                acc.set_password(user, pw, owner=True)
                return self._send(200, {"ok": True, "user": user, "session": acc.login(user, pw)})
            if path == "/api/auth/login":
                if self._locked():
                    return self._send(429, {"error": "too many wrong tries - wait 10 minutes"})
                token = acc.login(user, pw)
                if not token:
                    self._fail()
                    return self._send(403, {"error": "wrong username or password"})
                return self._send(200, {"ok": True, "user": user, "session": token})
            if path == "/api/auth/logout":
                acc.logout(self.headers.get("X-Arkhimedes-Session", ""))
                return self._send(200, {"ok": True})
            if path != "/api/auth/users":
                return self._send(404, {"error": "not found"})
            who = self._who() if self._allowed() else None
            if not who:
                return self._send(403, {"error": "forbidden"})
            op, out = data.get("op"), {"ok": True}
            if op == "password" and user == who[0]:
                acc.set_password(user, pw)
                out["session"] = acc.login(user, pw)
            elif not who[1]:
                return self._send(403, {"error": "only an owner can manage admin users"})
            elif op == "add":
                if user in acc.users():
                    return self._send(409, {"error": "that user already exists"})
                acc.set_password(user, pw, owner=bool(data.get("owner")), perms=data.get("perms") or [])
            elif op == "password":
                if user not in acc.users():
                    return self._send(404, {"error": "no such admin"})
                acc.set_password(user, pw)
            elif op == "access":
                acc.set_access(user, bool(data.get("owner")), data.get("perms") or [])
            elif op == "remove":
                if user == who[0]:
                    return self._send(400, {"error": "you cannot remove yourself"})
                acc.remove(user)
            else:
                return self._send(400, {"error": "unknown op"})
            out["users"] = acc.listing()
            return self._send(200, out)
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})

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
        status=store.setting("status", {}) or {}, status_lock=threading.Lock(), console={}, console_seq=[0],
        commands={}, accounts=Accounts(store), tribes=tribelinks.TribeLinks(store),
        mods=ModCheck(os.path.join(os.path.dirname(store.path), "mods.json"), cfg.get("curseforge_key") or ""),
        wiki=Wiki(os.path.expanduser(cfg.get("species_dir", os.path.join(DATA_HOME, "species")))),
        app_release={"current": __version__, "latest": None, "update_available": None,
                     "release_url": APP_RELEASES_URL, "checked_at": None, "checking": False, "error": None},
        app_release_lock=threading.Lock(),
        maps_dir=os.path.expanduser(cfg.get("maps_dir", os.path.join(DATA_HOME, "maps"))))
    shared["map_images"] = MapImages(shared["maps_dir"], shared["maps"])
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
    first = servers[0]
    shared["health_url"] = "%s://%s:%d/" % ("https" if first.tls else "http",
                                            "127.0.0.1" if host in ("0.0.0.0", "", "::") else "[%s]" % host if ":" in host else host,
                                            first.server_address[1])
    for srv in servers:
        srv.__dict__.update(shared)
        print("Arkhimedes %s on %s://%s:%s" % ("public page" if srv.public else "LAN page",
                                               "https" if srv.tls else "http", *srv.server_address[:2]), flush=True)
    threading.Thread(target=shared["mods"].loop, daemon=True).start()
    threading.Thread(target=update_loop, args=(servers[0],), daemon=True).start()
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers[0].serve_forever()
