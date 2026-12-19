"""Arkhimedes agent: runs next to the ARK server, reads its logs and save files,
and pushes parsed events to an Arkhimedes server (local or on another machine)."""
import collections
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import threading
import time
import urllib.request

from . import patch_notes

TS_RE = re.compile(r"^\[(\d{4})\.(\d\d)\.(\d\d)-(\d\d)\.(\d\d)\.(\d\d):\d+\]\[\s*\d+\]")
GAME_PREFIX_RE = re.compile(r"^\d{4}\.\d\d\.\d\d_\d\d\.\d\d\.\d\d: ")
JOIN_RE = re.compile(r"^(.+?) \[UniqueNetId:\w+ Platform:\w+\] (joined|left) this ARK!")
TRIBE_RE = re.compile(r"^Tribe (.+), ID (\d+): Day \d+, [\d:]+: (?:<RichColor[^>]*>)?(.*?)(?:</>)?\)?\s*$")
STARVE_RE = re.compile(r"^(.+) - Lvl (\d+) \((.+?)\) starved to death!$")
TAME_RE = re.compile(r"^(.+?) Tamed an? (.+) - Lvl (\d+) \((.+)\)!$")
LOST_RE = re.compile(r"^Your (.+) - Lvl (\d+) \((.+?)\) (was killed(?: by (.+?))?|starved to death|died|was destroyed)!?$")
DEATH_RE = re.compile(r"^(.+?) - Lvl (\d+) \(([^()]*)\) (?:was killed(?: by (.+?))?|died)!$")
SAVE_RE = re.compile(r"World Save Complete\. Took: ([\d.]+)")


def _clean_killer(k):
    if not k:
        return ""
    k = re.sub(r"\s*\([^()]*\)\s*$", "", k.strip())
    k = re.sub(r"^an? ", "", k)
    return re.sub(r" - Lvl \d+$", "", k).strip()


def _eid(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:20]


def parse_line(line, instance):
    m = TS_RE.match(line)
    if not m:
        return None
    t = int(datetime.datetime(*map(int, m.groups()), tzinfo=datetime.timezone.utc).timestamp())
    msg = GAME_PREFIX_RE.sub("", line[m.end():].strip())

    if msg.startswith("ServerPerf: "):
        kv = {}
        for tok in msg[12:].split():
            k, _, v = tok.partition("=")
            try:
                kv[k] = float(v)
            except ValueError:
                pass
        return {"id": _eid(instance, "perf", t), "t": t, "type": "perf",
                "fps": kv.get("fps"), "gt": kv.get("gtMs"), "gtmax": kv.get("gtMaxMs"),
                "players": int(kv.get("players", 0)), "npc": int(kv.get("npc", 0)),
                "structures": int(kv.get("structures", 0)), "save_ms": kv.get("saveMs", 0),
                "hitches": int(kv.get("hitches", 0)), "cores": kv.get("procCores")}
    if msg.startswith("Commandline: "):
        # never forward the command line itself: it contains the admin password
        return {"id": _eid(instance, "start", t), "t": t, "type": "start"}
    sm = SAVE_RE.search(msg)
    if sm:
        return {"id": _eid(instance, "save", t), "t": t, "type": "save", "secs": float(sm.group(1))}
    jm = JOIN_RE.match(msg)
    if jm:
        typ = "join" if jm.group(2) == "joined" else "leave"
        return {"id": _eid(instance, typ, t, jm.group(1)), "t": t, "type": typ, "name": jm.group(1)}
    tm = TRIBE_RE.match(msg)
    if tm:
        tribe, tid, inner = tm.group(1), int(tm.group(2)), tm.group(3).strip()
        base = {"t": t, "tribe": tribe, "tribe_id": tid}
        x = TAME_RE.match(inner)
        if x:
            who = "" if x.group(1) == "Your Tribe" else x.group(1)
            return dict(base, id=_eid(instance, "tame", t, tid, inner), type="tame", player=who,
                        dino=x.group(2), level=int(x.group(3)), species=x.group(4))
        x = LOST_RE.match(inner)
        if x:
            cause = "killed" if x.group(4).startswith("was killed") else x.group(4)
            return dict(base, id=_eid(instance, "lost", t, tid, inner), type="tame_lost", dino=x.group(1),
                        level=int(x.group(2)), species=x.group(3), cause=cause,
                        killer=_clean_killer(x.group(5)))
        x = STARVE_RE.match(inner)
        if x:
            return dict(base, id=_eid(instance, "starve", t, tid, inner), type="tame_starved", dino=x.group(1),
                        level=int(x.group(2)), species=x.group(3))
        if inner.startswith("Tribemember "):
            return None  # the global death line below covers tribe and tribeless players
        inner = re.sub(r" at -?\d+ -?\d+ -?\d+ -?[\d.]+ -?[\d.]+!$", "!", inner)  # drop coordinates
        return dict(base, id=_eid(instance, "tlog", t, tid, inner), type="tribe_log", text=inner)
    x = DEATH_RE.match(msg)
    if x:
        return {"id": _eid(instance, "death", t, x.group(1)), "t": t, "type": "death", "player": x.group(1),
                "level": int(x.group(2)), "tribe": x.group(3), "killer": _clean_killer(x.group(4))}
    x = TAME_RE.match(msg)
    if x and " of Tribe " not in x.group(1) and not x.group(1).startswith("Tribe "):
        return {"id": _eid(instance, "tame", t, msg), "t": t, "type": "tame", "player": x.group(1),
                "tribe": "", "tribe_id": 0, "dino": x.group(2), "level": int(x.group(3)), "species": x.group(4)}
    return None


# ---------- save-file roster (tribes, members, tame counts, character names) ----------
def _fstrings(b):
    out, i, n = [], 0, len(b)
    while i < n - 4:
        ln = int.from_bytes(b[i:i + 4], "little", signed=True)
        if 2 <= ln <= 256 and i + 4 + ln <= n and b[i + 3 + ln] == 0:
            s = b[i + 4:i + 3 + ln]
            if all(32 <= c < 127 or c >= 128 for c in s):
                try:
                    out.append((i, s.decode("utf-8")))
                    i += 4 + ln
                    continue
                except UnicodeDecodeError:
                    pass
        if -256 <= ln <= -2 and i + 4 - 2 * ln <= n:
            try:
                s = b[i + 4:i + 2 - 2 * ln].decode("utf-16-le")
                if s.isprintable():
                    out.append((i, s))
                    i += 4 - 2 * ln
                    continue
            except UnicodeDecodeError:
                pass
        i += 1
    return out


def _int_before_next(b, strs, idx):
    """value of an IntProperty: the int32 directly in front of the next string."""
    if idx + 1 < len(strs):
        pos = strs[idx + 1][0]
        return int.from_bytes(b[pos - 4:pos], "little", signed=True)
    return None


def read_tribe(path):
    b = open(path, "rb").read()
    s = _fstrings(b)
    vals = [v for _, v in s]
    tribe = {"id": int(os.path.basename(path).split(".")[0]), "name": "", "members": [], "dinos": None}
    if "TribeName" in vals:
        k = vals.index("TribeName")
        tribe["name"] = vals[k + 2] if k + 2 < len(vals) else ""
    if "MembersPlayerName" in vals:
        k = vals.index("MembersPlayerName") + 3
        while k < len(vals) and vals[k] not in ("MembersPlayerDataID", "None") and not vals[k].endswith("Property"):
            tribe["members"].append(vals[k])
            k += 1
    if "NumTribeDinos" in vals:
        k = vals.index("NumTribeDinos")
        v = _int_before_next(b, s, k + 1)
        if v is not None and 0 <= v < 100000:
            tribe["dinos"] = v
    return tribe


def read_profile(path):
    vals = [v for _, v in _fstrings(open(path, "rb").read())]
    out = {}
    for key, name in (("PlayerName", "platform"), ("PlayerCharacterName", "character")):
        if key in vals:
            k = vals.index(key)
            if k + 2 < len(vals):
                out[name] = vals[k + 2]
    return out if out.get("character") or out.get("platform") else None


def read_roster(save_dir):
    tribes, players = [], []
    for f in glob.glob(os.path.join(save_dir, "*.arktribe")):
        try:
            tribes.append(read_tribe(f))
        except Exception:  # noqa: BLE001 - an unreadable/changed save format must not stop log events
            pass
    for f in glob.glob(os.path.join(save_dir, "*.arkprofile")):
        try:
            p = read_profile(f)
            if p:
                players.append(p)
        except Exception:  # noqa: BLE001
            pass
    return {"tribes": tribes, "players": players}


# ---------- world save (ASA .ark = SQLite): player bodies and tamed dinos with positions ----------
NAME_RE = re.compile(rb"(....)(.)\x00\x00\x00([\x20-\x7e]{3,})\x00", re.S)
SPECIES_FIX = {"Ptero": "Pteranodon", "Doed": "Doedicurus", "Dilo": "Dilophosaur", "Para": "Parasaur",
               "Trike": "Triceratops", "Stego": "Stegosaurus", "Rex": "T-Rex", "Bronto": "Brontosaurus",
               "Argent": "Argentavis", "Spino": "Spinosaurus", "Anky": "Ankylosaurus", "Quetz": "Quetzal",
               "Carno": "Carnotaurus", "Saber": "Sabertooth", "Raptor": "Raptor", "Iguanodon": "Iguanodon"}


def _str_prop(v, names, prop):
    key = names.get(prop)
    sp = names.get("StrProperty")
    if not key or not sp:
        return None
    j = v.find(key + b"\0\0\0\0" + sp + b"\0\0\0\0")
    if j < 0:
        return None
    j += 16 + 4 + 4 + 1  # type params, size, flags
    ln = int.from_bytes(v[j:j + 4], "little", signed=True)
    if 0 < ln <= 512:
        return v[j + 4:j + 3 + ln].decode("utf-8", "replace")
    if -512 <= ln < 0:
        return v[j + 4:j + 2 - 2 * ln].decode("utf-16-le", "replace")
    return None


def _species(cls):
    s = cls.split(".")[-1]
    s = re.sub(r"_Character_BP.*$|_C$", "", s)
    s = SPECIES_FIX.get(s, s)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).replace("_", " ")


def read_world(path):
    """Player bodies (online or logged out) and tamed dinos from a world save.
    Never returns IDs, IPs or platform IDs - only names, tribe and coordinates."""
    import sqlite3
    db = sqlite3.connect("file:%s?mode=ro&immutable=1" % path, uri=True)
    try:
        hdr = db.execute("SELECT value FROM custom WHERE key='SaveHeader'").fetchone()[0]
        trs = db.execute("SELECT value FROM custom WHERE key='ActorTransforms'").fetchone()[0]
        names, rev = {}, {}
        for m in NAME_RE.finditer(hdr):
            if m.group(2)[0] == len(m.group(3)) + 1:
                n = m.group(3).decode()
                names[n] = m.group(1)
                rev[m.group(1)] = n
        pawn_ids = [i for n, i in names.items() if "/PlayerPawn" in n and n.endswith("_C")]
        tn = names.get("TribeName")
        if not pawn_ids:
            return None
        q = "SELECT key, value FROM game WHERE substr(value,1,4) IN (%s)" % ",".join("?" * len(pawn_ids))
        args = list(pawn_ids)
        if tn:
            q += " OR instr(value, ?) > 0"
            args.append(tn + b"\0\0\0\0" + names.get("StrProperty", b""))
        objs = db.execute(q, args).fetchall()
    finally:
        db.close()
    want = {bytes(k): v for k, v in objs}
    pos = {}
    for o in range(0, len(trs) - 71, 72):
        k = trs[o:o + 16]
        if k in want:
            pos[k] = [round(c) for c in struct.unpack_from("<3d", trs, o + 16)]
    players, dinos = [], []
    for k, v in want.items():
        if k not in pos:
            continue
        cls = rev.get(v[:4], "")
        x, y, z = pos[k]
        tribe = _str_prop(v, names, "TribeName") or ""
        if v[:4] in pawn_ids:
            name = _str_prop(v, names, "PlayerName")
            if name:
                players.append({"name": name, "platform": _str_prop(v, names, "PlatformProfileName") or "",
                                "tribe": tribe, "x": x, "y": y, "z": z})
        elif "_Character_BP" in cls and tribe:
            sp = _species(cls)
            dinos.append({"name": _str_prop(v, names, "TamedName") or sp, "species": sp,
                          "tribe": tribe, "x": x, "y": y, "z": z})
    return {"players": players, "dinos": dinos}


def world_saves(save_dir):
    """(live save, [timestamped backups]) for the map folder."""
    m = os.path.basename(os.path.normpath(save_dir))
    live = os.path.join(save_dir, m + ".ark")
    backups = sorted(glob.glob(os.path.join(save_dir, m + "_*.ark")), key=os.path.getmtime)
    return (live if os.path.exists(live) else None), backups


def pos_event(inst, path, mtime, mapname, snap_path=None):
    w = read_world(snap_path or path)
    if not w:
        return None
    return {"id": _eid(inst, "pos", int(mtime)), "t": int(mtime), "type": "pos", "map": mapname, **w}


def snapshot_live(path, cache_dir):
    """Copy the live save once ARK has finished writing it, so we never hold a lock ARK needs."""
    st = os.stat(path)
    if time.time() - st.st_mtime < 10:
        return None
    os.makedirs(cache_dir, exist_ok=True)
    tmp = os.path.join(cache_dir, "world.ark")
    shutil.copyfile(path, tmp)
    if os.stat(path).st_mtime != st.st_mtime:
        return None
    return tmp, st.st_mtime


# ---------- log tailing with rotation (ShooterGame.log -> ShooterGame-backup-*.log) ----------
class Tail:
    def __init__(self, log_dir, state):
        self.dir = log_dir
        self.st = state
        self.st.setdefault("done", [])

    def _read(self, path, off, limit):
        with open(path, "rb") as fh:
            fh.seek(off)
            data = fh.read(limit)
        cut = data.rfind(b"\n") + 1
        return data[:cut].decode("utf-8", "replace").splitlines(), off + cut, cut < len(data) or len(data) == limit

    def poll(self, limit=4_000_000):
        """returns (lines, commit) - call commit() after the lines were delivered."""
        cur = os.path.join(self.dir, "ShooterGame.log")
        backups = sorted(glob.glob(os.path.join(self.dir, "ShooterGame-backup-*.log")))
        new = dict(self.st)
        new["done"] = list(self.st["done"])
        ino = self.st.get("ino")
        # 1) the file we were reading has been rotated: finish it from the saved offset
        for b in backups:
            if ino and os.stat(b).st_ino == ino and os.path.basename(b) not in new["done"]:
                lines, off, more = self._read(b, self.st.get("off", 0), limit)
                if more:
                    new["off"] = off
                else:
                    new["done"].append(os.path.basename(b))
                    new.pop("ino", None)
                    new["off"] = 0
                return lines, lambda: self.st.update(new)
        # 2) first run: backfill older logs we have never seen
        for b in backups:
            name = os.path.basename(b)
            if name not in new["done"]:
                off = self.st.get("bf_off", 0) if self.st.get("bf") == name else 0
                lines, off2, more = self._read(b, off, limit)
                if more:
                    new.update(bf=name, bf_off=off2)
                else:
                    new["done"].append(name)
                    new.pop("bf", None)
                    new.pop("bf_off", None)
                return lines, lambda: self.st.update(new)
        # 3) the live log
        if not os.path.exists(cur):
            return [], lambda: None
        st = os.stat(cur)
        off = self.st.get("off", 0) if st.st_ino == ino and st.st_size >= self.st.get("off", 0) else 0
        lines, off2, _ = self._read(cur, off, limit)
        new.update(ino=st.st_ino, off=off2)
        new["done"] = new["done"][-200:]
        return lines, lambda: self.st.update(new)


def post(url, key, payload, timeout=20):
    req = urllib.request.Request(url.rstrip("/") + "/api/ingest", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "X-Stats-Key": key}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def live_file(cfg):
    """live.json written by the LivePositions AsaApi plugin (ShooterGame/Binaries/Win64/ArkApi/Plugins/...)."""
    if cfg.get("live_file"):
        return os.path.expanduser(cfg["live_file"])
    game = os.path.dirname(os.path.dirname(os.path.dirname(os.path.normpath(os.path.expanduser(cfg["save_dir"])))))
    return os.path.join(game, "Binaries", "Win64", "ArkApi", "Plugins", "LivePositions", "live.json")


def plugin_events(cfg, inst, state, state_path):
    """Forward complete JSONL events from LivePositions; the server deduplicates retries by event ID."""
    path = os.path.expanduser(cfg.get("events_file") or os.path.join(os.path.dirname(live_file(cfg)), "events.jsonl"))
    rotated = path + ".1"
    if not os.path.isfile(path):
        return False

    cursor = state.get("plugin_events", {})
    current = os.stat(path)
    candidates = []
    if os.path.isfile(rotated):
        old = os.stat(rotated)
        if cursor.get("ino") == old.st_ino:
            candidates.append((rotated, cursor.get("off", 0)))
            candidates.append((path, 0))
        elif cursor.get("ino") == current.st_ino:
            candidates.append((path, cursor.get("off", 0)))
        else:
            candidates.append((path, 0))
    elif cursor.get("ino") == current.st_ino:
        candidates.append((path, cursor.get("off", 0)))
    else:
        candidates.append((path, 0))

    progressed = False
    next_cursor = cursor.copy()
    for candidate, offset in candidates:
        st = os.stat(candidate)
        if offset > st.st_size:
            offset = 0
        with open(candidate, "rb") as fh:
            fh.seek(offset)
            data = fh.read(4_000_000)
        cut = data.rfind(b"\n") + 1
        if cut:
            batch = []
            for line in data[:cut].splitlines():
                try:
                    event = json.loads(line)
                except ValueError as exc:
                    print("agent plugin-events: invalid JSON at byte %d: %s" % (offset, exc),
                          file=sys.stderr, flush=True)
                    continue
                if isinstance(event, dict) and event.get("id") and event.get("type") and "t" in event:
                    batch.append(event)
            for i in range(0, len(batch), 500):
                post(cfg["server_url"], cfg["key"], {"instance": inst, "events": batch[i:i + 500],
                                                     "roster": None})
            next_cursor = {"ino": st.st_ino, "off": offset + cut}
            progressed = True
        if len(data) == 4_000_000 and cut == len(data):
            break

    if progressed:
        state["plugin_events"] = next_cursor
        tmp = state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
        os.replace(tmp, state_path)
    return progressed


ASA_APP_ID = "2430930"
ACF_RE = re.compile(r'"(buildid|LastUpdated)"\s+"(\d+)"')
ARK_VERSION_RE = re.compile(rb"ARK Version: ([\d.]+)")


def ark_root(cfg):
    if cfg.get("ark_root"):
        return os.path.expanduser(cfg["ark_root"])
    # save_dir is <root>/ShooterGame/Saved/SavedArks/<map>
    path = os.path.normpath(os.path.expanduser(cfg["save_dir"]))
    for _ in range(4):
        path = os.path.dirname(path)
    return path


def installed_build(cfg):
    """Build ID SteamCMD recorded for the dedicated server, plus the version the game printed at startup."""
    try:
        with open(os.path.join(ark_root(cfg), "steamapps", "appmanifest_%s.acf" % ASA_APP_ID),
                  encoding="utf-8", errors="replace") as fh:
            acf = dict(ACF_RE.findall(fh.read()))
    except OSError:
        return None
    if "buildid" not in acf:
        return None
    version = None
    try:
        with open(os.path.join(os.path.expanduser(cfg["log_dir"]), "ShooterGame.log"), "rb") as fh:
            m = ARK_VERSION_RE.search(fh.read(1_000_000))
            version = m.group(1).decode() if m else None
    except OSError:
        pass
    return {"build": acf["buildid"], "updated": int(acf.get("LastUpdated", 0)), "version": version}


def latest_build(timeout=15):
    """Newest public build on Steam, via the free steamcmd.net mirror of app_info_print."""
    req = urllib.request.Request("https://api.steamcmd.net/v1/info/" + ASA_APP_ID,
                                 headers={"User-Agent": "Arkhimedes"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        public = json.loads(r.read())["data"][ASA_APP_ID]["depots"]["branches"]["public"]
    return {"build": str(public["buildid"]), "released": int(public.get("timeupdated", 0))}


def official_version(timeout=30):
    """Most common version among official servers, which update within minutes of a release."""
    req = urllib.request.Request("https://cdn2.arkdedicated.com/servers/asa/officialserverlist.json",
                                 headers={"User-Agent": "Arkhimedes"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        servers = json.loads(r.read())
    counts = {}
    for s in servers:
        if isinstance(s, dict) and s.get("BuildId") is not None:
            v = "%s.%s" % (s["BuildId"], s.get("MinorBuildId", 0))
            counts[v] = counts.get(v, 0) + 1
    return max(counts, key=counts.get) if counts else None


def _version_parts(version):
    if not version or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version):
        return ()
    return tuple(map(int, version.split(".")))


def game_version(cfg, inst, known):
    """Report changes in the installed build, available update or matching patch notes."""
    have = installed_build(cfg)
    if not have:
        return None
    try:
        known.update(latest_build())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("agent update-check: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
    latest = known.get("build") or ""
    pending = latest.isdecimal() and int(latest) > int(have["build"])
    new_version = known.get("new_version") if pending and known.get("version_for") == latest else None
    current_parts = _version_parts(have["version"])
    # The steamcmd.net mirror can lag Steam by hours; official servers running a newer version also mean an update.
    if (pending or current_parts) and _version_parts(new_version) <= current_parts:
        new_version = None
        try:
            official = official_version()
            if _version_parts(official) > current_parts:
                new_version, pending = official, True
                known.update(new_version=official, version_for=latest)
        except (OSError, ValueError, TypeError) as exc:
            print("agent update-check: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)

    target_version = new_version if pending else have["version"]
    if target_version and known.get("notes_for") != target_version:
        try:
            heading = patch_notes.fetch_heading(target_version)
            if heading:
                known.update(notes_for=target_version, notes_heading=heading)
        except (OSError, ValueError) as exc:
            print("agent patch-notes: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
    notes_heading = known.get("notes_heading") if target_version and known.get("notes_for") == target_version else None
    ev = {"id": _eid("gamever", inst, have["build"], have["version"], latest or None, new_version, notes_heading),
          "t": int(time.time()), "type": "gamever", "build": have["build"], "version": have["version"],
          "installed": have["updated"], "latest": latest or None, "released": known.get("released"),
          "latest_version": new_version, "notes_heading": notes_heading}
    post(cfg["server_url"], cfg["key"], {"instance": inst, "events": [ev], "roster": None})
    return ev


def live_loop(cfg, inst):
    """Forward each new live.json to the server; quiet while the plugin isn't running."""
    path, url, last, failed = live_file(cfg), cfg["server_url"].rstrip("/") + "/api/live", 0, False
    while True:
        time.sleep(0.5)
        try:
            mt = os.path.getmtime(path)
            if mt == last or time.time() - mt > 15:
                continue
            last = mt
            with open(path, "rb") as fh:
                data = json.loads(fh.read() or b"{}")
            data["instance"] = inst
            req = urllib.request.Request(url, data=json.dumps(data).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-Stats-Key": cfg["key"]})
            urllib.request.urlopen(req, timeout=5).read()
            failed = False
        except (OSError, ValueError) as exc:
            if not failed and not isinstance(exc, FileNotFoundError):
                print("agent live: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
            failed = True


STATUS_EVERY = 30
CONSOLE_KEEP = 400
SECRET_RE = re.compile(r"(?i)((?:Server)?(?:Admin)?Password\s*[=:]\s*)[^?&\s\"']+")
MOD_DIR_RE = re.compile(r"^(\d+)_(\d+)$")
GUS = os.path.join("ShooterGame", "Saved", "Config", "WindowsServer", "GameUserSettings.ini")


def redact(line):
    return SECRET_RE.sub(r"\1***", line.rstrip("\r\n"))[:600]


def ini_values(cfg):
    try:
        with open(os.path.join(ark_root(cfg), GUS), encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return {}
    return {k.casefold(): v.strip() for k, v in re.findall(r"^\s*([A-Za-z]+)\s*=(.*)$", text, re.M)}


def game_args(cfg):
    """Command line of this instance's running ARK process (Linux /proc, including Wine/Proton)."""
    root = os.path.normpath(ark_root(cfg))
    marks = {root.casefold(), root.replace("/", "\\").casefold()}
    for path in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(path, "rb") as fh:
                args = fh.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        low = args.casefold()
        if ("arkascendedserver" in low or "asaapiloader" in low) and any(m in low for m in marks):
            return args
    return ""


def installed_mods(cfg, args, ini):
    """Mods in ShooterGame/Binaries/Win64/ShooterGame/Mods/<game>/<mod id>_<file id>/<name>."""
    found = {}
    base = os.path.join(ark_root(cfg), "ShooterGame", "Binaries", "Win64", "ShooterGame", "Mods")
    for folder in glob.glob(os.path.join(base, "*", "*")):
        m = MOD_DIR_RE.match(os.path.basename(folder))
        if not m or not os.path.isdir(folder):
            continue
        names = [n for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n))]
        mod = {"id": m.group(1), "file": m.group(2), "name": names[0] if names else None,
               "installed": int(os.path.getmtime(folder))}
        if mod["id"] not in found or int(mod["file"]) > int(found[mod["id"]]["file"]):
            found[mod["id"]] = mod
    active = re.search(r"-mods=([\d,]+)", args, re.I)
    active = (active.group(1) if active else ini.get("activemods", "")).split(",")
    active = [a.strip() for a in active if a.strip().isdecimal()]
    for mod_id in active:
        found.setdefault(mod_id, {"id": mod_id, "file": None, "name": None, "installed": None})
    for mod in found.values():
        mod["active"] = mod["id"] in active
    return sorted(found.values(), key=lambda m: (not m["active"], (m["name"] or m["id"]).casefold()))


def agent_status(cfg, inst):
    args, ini = game_args(cfg), ini_values(cfg)
    cluster = cfg.get("cluster")
    if cluster is None:
        m = re.search(r"-clusterid=(\S+)", args, re.I)
        cluster = m.group(1) if m else ""
    lf = live_file(cfg)
    try:
        plugin_age = time.time() - os.path.getmtime(lf)
    except OSError:
        plugin_age = None
    from . import __version__
    return {"version": __version__, "host": os.uname().nodename if hasattr(os, "uname") else "",
            "running": bool(args), "cluster": str(cluster)[:64], "session": ini.get("sessionname", "")[:120],
            "map": os.path.basename(os.path.normpath(os.path.expanduser(cfg["save_dir"]))),
            "plugin_age": plugin_age, "mods": installed_mods(cfg, args, ini),
            "can_restart": bool(cfg.get("restart_command")), "can_update": bool(cfg.get("start_command"))}


def rcon_settings(cfg):
    ini, args = ini_values(cfg), game_args(cfg)
    m = re.search(r"[?\s]ServerAdminPassword=([^?\s]+)", args)
    port = re.search(r"[?\s]RCONPort=(\d+)", args)
    return (int(cfg.get("rcon_port") or (port.group(1) if port else ini.get("rconport") or 27020)),
            ini.get("serveradminpassword") or (m.group(1) if m else ""))


def save_world(cfg, say, timeout=180):
    """SaveWorld over RCON, then wait until the .ark file has been written and left alone for 5 s."""
    pattern = os.path.join(os.path.expanduser(cfg["save_dir"]), "*.ark")
    before = max([os.path.getmtime(f) for f in glob.glob(pattern)] or [0])
    say("SaveWorld")
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(3)
        now = max([os.path.getmtime(f) for f in glob.glob(pattern)] or [0])
        if now > before and time.time() - now > 5:
            return
    raise TimeoutError("the world save did not finish within %d minutes; cancelled" % (timeout // 60))


def safe_restart(cfg, report):
    """Warn players, save the world, then run the configured restart command (never through a shell)."""
    import shlex
    import subprocess
    from . import rcon
    port, password = rcon_settings(cfg)
    warn = max(0, min(int(cfg.get("restart_warning", 60)), 600))
    say = lambda text: rcon.command(port, password, text, timeout=10)  # noqa: E731
    try:
        if warn:
            say("Broadcast Server restart in %d seconds. The world is saved first." % warn)
            report("warned players, restarting in %d s" % warn)
            time.sleep(warn)
        save_world(cfg, say)
    except (OSError, ValueError, PermissionError, struct.error) as exc:
        return report("restart cancelled: %s" % exc, False)
    report("world saved, restarting")
    done = subprocess.run(shlex.split(cfg["restart_command"]), capture_output=True, text=True, timeout=300)
    if done.returncode:
        return report("restart command failed (%d): %s" % (done.returncode, (done.stderr or done.stdout)[-300:]), False)
    return report("restart command finished", True)

FORCE_WARNINGS = (300, 240, 180, 120, 60, 30, 10)
RECHECK_AT = [0.0]  # when to re-run the version check after an update (once the game has logged its version)


def online_players(say):
    """Player count from RCON ListPlayers; ARK answers "No Players Connected" when empty."""
    reply = say("ListPlayers")
    if "no players connected" in reply.casefold():
        return 0
    return len(re.findall(r"^\s*\d+\.\s", reply, re.M))


def ark_update(cfg, report, force=False, sleep=time.sleep):
    """Save, stop, update with SteamCMD (plus AsaApi when installed) and start ARK again.

    Without force it only runs when nobody is online; with force players get a 5 minute countdown."""
    import shlex
    import subprocess
    from pathlib import Path
    from . import rcon
    root = Path(ark_root(cfg))
    port, password = rcon_settings(cfg)
    say = lambda text: rcon.command(port, password, text, timeout=10)  # noqa: E731
    run = lambda key: subprocess.run(shlex.split(cfg[key]), capture_output=True, text=True, timeout=300)  # noqa: E731
    was_running = bool(game_args(cfg))
    try:
        if was_running:
            players = online_players(say)
            if players and not force:
                return report("update skipped: %d player%s online" % (players, "" if players == 1 else "s"), False)
            if players:
                for i, left in enumerate(FORCE_WARNINGS):
                    say("Broadcast Server update in %s. The world is saved first." %
                        ("%d minute%s" % (left // 60, "" if left == 60 else "s") if left >= 60 else "%d seconds" % left))
                    report("players warned: ARK update in %d s" % left)
                    sleep(left - (FORCE_WARNINGS[i + 1] if i + 1 < len(FORCE_WARNINGS) else 0))
            report("saving the world")
            save_world(cfg, say)
    except (OSError, ValueError, PermissionError, struct.error) as exc:
        return report("update cancelled: %s" % exc, False)
    if was_running:
        report("world saved, stopping ARK")
        if cfg.get("stop_command"):
            done = run("stop_command")
            if done.returncode:
                return report("stop command failed (%d): %s" % (done.returncode, (done.stderr or done.stdout)[-300:]),
                              False)
        else:
            try:
                say("DoExit")
            except (OSError, ConnectionError):
                pass  # the server closes RCON while it exits
        deadline = time.time() + 300
        while game_args(cfg) and time.time() < deadline:
            sleep(3)
        if game_args(cfg):
            return report("ARK did not stop within 5 minutes; update cancelled", False)
    failed = None
    try:
        from .update_ark import DATA, LOADER, WIN64, app_update, refresh_asaapi
        before = (installed_build(cfg) or {}).get("build")
        report("downloading the ARK update with SteamCMD")
        app_update(root, Path(os.path.expanduser(cfg["steam_dir"])) if cfg.get("steam_dir") else DATA / "steamcmd")
        after = (installed_build(cfg) or {}).get("build")
        if (root / WIN64 / LOADER).is_file():
            report("updating AsaApi")
            try:
                refresh_asaapi(root)
            except Exception as exc:  # noqa: BLE001 - ARK itself is updated; keep going
                failed = "AsaApi update failed (%s)" % exc
    except Exception as exc:  # noqa: BLE001 - always try to start ARK again
        failed, before, after = "SteamCMD update failed (%s)" % exc, None, None
    RECHECK_AT[0] = time.time() + 300
    if not was_running:
        if failed and after is None:
            return report(failed, False)
        return report("ARK updated (build %s -> %s)%s; it was not running, so it was left stopped"
                      % (before or "?", after or "?", "; " + failed if failed else ""), not failed)
    report("starting ARK")
    done = run("start_command")
    if done.returncode:
        return report("%sstart command failed (%d): %s" % (failed + "; " if failed else "", done.returncode,
                                                           (done.stderr or done.stdout)[-300:]), False)
    if failed and after is None:
        return report(failed + "; ARK started again on the old version", False)
    return report("ARK updated (build %s -> %s)%s and started" % (before or "?", after or "?",
                                                                   "; " + failed if failed else ""), not failed)


NET = {"data": None, "action": None, "pending": None, "wake": threading.Event()}
NET_EVERY = 3600


def net_loop(cfg, inst):
    """Network check at start, every hour and on request; open/close the game port with UPnP on request."""
    from . import netcheck
    while True:
        NET["wake"].wait(NET_EVERY)
        NET["wake"].clear()
        op, NET["pending"] = NET.get("pending"), None
        args, ini = game_args(cfg), ini_values(cfg)
        if op:
            try:
                msg = (netcheck.open_port(inst, args, ini) if op == "upnp_open" else netcheck.close_port(args, ini))
                NET["action"] = {"op": op, "ok": True, "msg": msg, "t": int(time.time())}
            except (OSError, ValueError, netcheck.RouterError) as exc:
                NET["action"] = {"op": op, "ok": False, "msg": str(exc), "t": int(time.time())}
        try:
            NET["data"] = dict(netcheck.check(args, ini), action=NET["action"])
        except Exception as exc:  # noqa: BLE001 - never stop the agent
            NET["data"] = {"t": int(time.time()), "errors": ["network check failed: %s" % exc], "action": NET["action"]}


def status_loop(cfg, inst, console):
    """Heartbeat with server details and new console lines; runs commands queued on the admin page."""
    url = cfg["server_url"].rstrip("/") + "/api/status"
    sent, result, busy = 0, None, threading.Lock()
    while True:
        try:
            st = agent_status(cfg, inst)
            st["net"] = NET["data"]
            seq = console["seq"]
            lines = list(console["lines"])[-min(CONSOLE_KEEP, seq - sent):] if seq > sent else []
            body = {"instance": inst, "status": st, "console": lines, "result": result}
            req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-Stats-Key": cfg["key"]})
            with urllib.request.urlopen(req, timeout=20) as r:
                reply = json.loads(r.read() or b"{}")
            sent = seq
            for cmd in reply.get("commands") or []:
                op = cmd.get("op")
                if op in ("netcheck", "upnp_open", "upnp_close"):
                    if cfg.get("net_check", True):
                        NET["pending"] = op if op != "netcheck" else NET.get("pending")
                        NET["wake"].set()
                    continue
                allowed = {"restart": st["can_restart"], "ark_update": st["can_update"]}.get(op)
                if allowed is None:
                    continue
                if allowed and busy.acquire(blocking=False):
                    def report(msg, ok=None, cid=cmd.get("id")):
                        nonlocal result
                        result = {"id": cid, "ok": ok, "msg": msg, "t": int(time.time())}
                        if ok is not None:
                            busy.release()
                    report("%s started" % ("restart" if op == "restart" else "ARK update"))

                    def work(report=report, op=op, force=bool(cmd.get("force"))):
                        try:
                            if op == "restart":
                                safe_restart(cfg, report)
                            else:
                                ark_update(cfg, report, force)
                        except Exception as exc:  # noqa: BLE001
                            report("%s failed: %s" % (op.replace("_", " "), exc), False)
                    threading.Thread(target=work, daemon=True).start()
                else:
                    result = {"id": cmd.get("id"), "ok": False, "t": int(time.time()),
                              "msg": "a restart or update is already running" if allowed else
                              "restart is not enabled for this agent (set restart_command)" if op == "restart"
                              else "ARK updates are not enabled for this agent (set start_command)"}
        except Exception as exc:  # noqa: BLE001 - the heartbeat must never stop the agent
            print("agent status: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
        time.sleep(STATUS_EVERY)


def run(cfg_path):
    cfg = json.load(open(os.path.expanduser(cfg_path), encoding="utf-8-sig"))
    inst = cfg["instance"]
    state_path = os.path.expanduser(cfg.get("state", "~/.local/state/arkhimedes/agent-%s.json" % inst))
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    try:
        state = json.load(open(state_path, encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    tail = Tail(os.path.expanduser(cfg["log_dir"]), state.setdefault("tail", {}))
    save_dir = os.path.expanduser(cfg["save_dir"])
    interval = float(cfg.get("interval", 15))
    last_roster, roster_mtime = 0, 0
    check_every, last_check, known = float(cfg.get("update_check_hours", 1)) * 3600, 0, {}
    print("Arkhimedes agent %s -> %s" % (inst, cfg["server_url"]), flush=True)
    if cfg.get("live", True):
        threading.Thread(target=live_loop, args=(cfg, inst), daemon=True).start()
    console = {"lines": collections.deque(maxlen=CONSOLE_KEEP), "seq": 0}
    if cfg.get("status", True):
        threading.Thread(target=status_loop, args=(cfg, inst, console), daemon=True).start()
        if cfg.get("net_check", True):
            NET["wake"].set()
            threading.Thread(target=net_loop, args=(cfg, inst), daemon=True).start()
    while True:
        busy = False
        try:
            lines, commit = tail.poll()
            console["lines"].extend(redact(ln) for ln in lines if ln.strip())
            console["seq"] += sum(1 for ln in lines if ln.strip())
            events = [e for e in (parse_line(ln, inst) for ln in lines) if e]
            roster = None
            mt = max([os.path.getmtime(f) for f in glob.glob(os.path.join(save_dir, "*.ark*"))
                      if f.endswith((".arktribe", ".arkprofile"))] or [0])
            if mt > roster_mtime or time.time() - last_roster > 3600:
                try:
                    roster = read_roster(save_dir)
                except Exception as exc:  # noqa: BLE001 - e.g. save format changed by a game update
                    print("agent roster: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
                    roster_mtime, last_roster = mt, time.time()
            for i in range(0, max(1, len(events)), 1500):
                post(cfg["server_url"], cfg["key"], {"instance": inst, "events": events[i:i + 1500],
                                                     "roster": roster if i == 0 else None})
            if roster is not None:
                roster_mtime, last_roster = mt, time.time()
            commit()
            tmp = state_path + ".tmp"
            json.dump(state, open(tmp, "w", encoding="utf-8"))
            os.replace(tmp, state_path)
            busy = bool(lines)
        except Exception as exc:  # noqa: BLE001 - keep running, retry next round
            print("agent: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
        if not busy and cfg.get("positions", True):
            try:
                busy = positions(cfg, inst, save_dir, state, state_path)
            except Exception as exc:  # noqa: BLE001
                print("agent positions: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
        if cfg.get("plugin_events", True):
            try:
                busy = plugin_events(cfg, inst, state, state_path) or busy
            except Exception as exc:  # noqa: BLE001
                print("agent plugin-events: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
        if RECHECK_AT[0] and time.time() >= RECHECK_AT[0]:
            RECHECK_AT[0], last_check = 0.0, 0
        if check_every > 0 and time.time() - last_check >= check_every:
            last_check = time.time()
            try:
                game_version(cfg, inst, known)
            except Exception as exc:  # noqa: BLE001
                print("agent update-check: %s: %s" % (exc.__class__.__name__, exc), file=sys.stderr, flush=True)
        time.sleep(0.2 if busy else interval)


def positions(cfg, inst, save_dir, state, state_path):
    """One world save per call: older backups first (history), then the live save when it changes."""
    mapname = os.path.basename(os.path.normpath(save_dir))
    live, backups = world_saves(save_dir)
    done = state.setdefault("pos_done", [])
    ev, mark = None, None
    todo = [b for b in backups if os.path.basename(b) not in done]
    if todo:
        b = todo[0]
        ev = pos_event(inst, b, os.path.getmtime(b), mapname)
        mark = lambda: done.append(os.path.basename(b))  # noqa: E731
    elif live and os.path.getmtime(live) > state.get("pos_live", 0):
        snap = snapshot_live(live, os.path.join(os.path.dirname(state_path), "cache-" + inst))
        if not snap:
            return False
        ev = pos_event(inst, live, snap[1], mapname, snap[0])
        os.remove(snap[0])
        mark = lambda: state.update(pos_live=snap[1])  # noqa: E731
    else:
        return False
    if ev:
        post(cfg["server_url"], cfg["key"], {"instance": inst, "events": [ev], "roster": None})
    mark()
    del done[:-500]
    tmp = state_path + ".tmp"
    json.dump(state, open(tmp, "w", encoding="utf-8"))
    os.replace(tmp, state_path)
    return bool(todo)
