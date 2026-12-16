"""Secret per-tribe links: which sections each tribe may see, and how often its page is opened."""
import hashlib
import hmac
import secrets
import threading
import time
from datetime import date

SECTIONS = ("overview", "map", "discovery", "resources", "dinos", "breeding", "deaths", "crafting", "history",
            "kiosk", "leaderboard", "server")
DEFAULT_SECTIONS = ("overview", "map", "discovery", "resources", "dinos", "breeding", "deaths", "crafting",
                    "history", "kiosk")
# page tab -> section that must be on for a tribe link to show it
TAB_SECTION = {"overview": "overview", "map": ("map", "discovery"), "resources": "resources", "dinos": "dinos",
               "tames": "dinos", "breeding": "breeding", "daily": "overview", "server": "server",
               "tribes": "overview", "players": "overview", "awards": "overview", "crafting": "crafting",
               "feed": "history", "history": "history", "kiosk": "kiosk", "leaderboard": "leaderboard"}
KEEP_DAYS = 30
KEEP_VISITORS = 2000


def clean_sections(value):
    if not isinstance(value, (list, tuple)):
        raise ValueError("sections must be a list")
    return [s for s in SECTIONS if s in value]


def tabs_for(sections):
    on = set(sections)
    return {tab: any(s in on for s in (sec if isinstance(sec, tuple) else (sec,))) for tab, sec in TAB_SECTION.items()}


class TribeLinks:
    """Settings "tribes" {name: {token, created, sections}} and "tribe_views" {name: {views, last, days, seen}}."""

    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()

    def all(self):
        return self.store.setting("tribes", {}) or {}

    def views(self):
        return self.store.setting("tribe_views", {}) or {}

    def find(self, token):
        """The tribe name for a link code, else None (constant-time compare against every code)."""
        hit = None
        for name, cfg in self.all().items():
            if cfg.get("token") and hmac.compare_digest(str(cfg["token"]), str(token or "")):
                hit = name
        return hit

    def get(self, name):
        return self.all().get(name)

    def link(self, name, new=False):
        with self.lock:
            tribes = self.all()
            cfg = dict(tribes.get(name) or {"sections": list(DEFAULT_SECTIONS)})
            if new or not cfg.get("token"):
                cfg.update(token=secrets.token_urlsafe(16), created=int(time.time()))
            tribes[name] = cfg
            self.store.setting_set("tribes", tribes)
            return cfg

    def revoke(self, name):
        with self.lock:
            tribes = self.all()
            if name in tribes:
                tribes[name].pop("token", None)
                self.store.setting_set("tribes", tribes)

    def set_sections(self, name, sections):
        with self.lock:
            tribes = self.all()
            cfg = dict(tribes.get(name) or {})
            cfg["sections"] = clean_sections(sections)
            tribes[name] = cfg
            self.store.setting_set("tribes", tribes)
            return cfg

    def count(self, name, ip, agent):
        """One page load through a tribe link: total, per day (30 days), unique visitors (hashed)."""
        with self.lock:
            views = self.views()
            v = views.get(name) or {"views": 0, "days": {}, "seen": []}
            now = int(time.time())
            today = date.fromtimestamp(now).isoformat()
            v["views"] = v.get("views", 0) + 1
            v["last"] = now
            days = dict(v.get("days") or {})
            days[today] = days.get(today, 0) + 1
            v["days"] = dict(sorted(days.items())[-KEEP_DAYS:])
            who = hashlib.sha256(("%s|%s|%s" % (name, ip, agent)).encode()).hexdigest()[:16]
            seen = list(v.get("seen") or [])
            if who not in seen:
                seen = (seen + [who])[-KEEP_VISITORS:]
                v["visitors"] = v.get("visitors", 0) + 1
            v["seen"] = seen
            views[name] = v
            self.store.setting_set("tribe_views", views)

    def stats(self, name):
        v = self.views().get(name) or {}
        days = v.get("days") or {}
        week = sum(n for d, n in days.items() if (date.today() - date.fromisoformat(d)).days < 7)
        return {"views": v.get("views", 0), "visitors": v.get("visitors", 0), "last": v.get("last"),
                "week": week, "days": days}
