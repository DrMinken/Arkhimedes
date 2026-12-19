"""Admin accounts for the web page: salted PBKDF2 password hashes and login sessions, kept in stats.db.

    python3 -m arkhimedes admin CONFIG.json [USERNAME]   create an admin or set a new password
"""
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import time

ITERATIONS = 240_000
SESSION_DAYS = 30
MIN_PASSWORD = 8
USER_RE = re.compile(r"^[A-Za-z0-9_.@-]{1,32}$")
# what the owner can hand out to other admin users; the owner (and the shared key) can do everything
PERMS = ("servers", "restart", "updates", "network", "console", "mods", "tabs", "tribes", "kiosk", "pins")
_DUMMY = []


def hash_password(password, iterations=ITERATIONS):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt.hex(), digest.hex())


def verify_password(password, stored):
    try:
        algo, iterations, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


def check_new(user, password):
    """Raise ValueError when a username or password is not acceptable."""
    if not USER_RE.match(user or ""):
        raise ValueError("use 1-32 letters, numbers, dots, dashes, underscores or @ for the username")
    if len(password or "") < MIN_PASSWORD:
        raise ValueError("the password needs at least %d characters" % MIN_PASSWORD)
    if len(password) > 256:
        raise ValueError("the password is too long")


class Accounts:
    """Admins and sessions on top of the settings table; only hashes are stored (sessions as SHA-256)."""

    def __init__(self, store):
        self.store = store

    def users(self):
        return self.store.setting("admins", {}) or {}

    def has_admin(self):
        return bool(self.users())

    def set_password(self, user, password, owner=None, perms=None):
        """Create a user or set a new password. The very first user is always the owner."""
        check_new(user, password)
        users = self.users()
        old = users.get(user) or {}
        is_owner = bool(old.get("owner")) if owner is None else bool(owner)
        if not users or not any(u.get("owner") for n, u in users.items() if n != user) and old.get("owner"):
            is_owner = True
        users[user] = {"hash": hash_password(password), "created": old.get("created") or int(time.time()),
                       "owner": is_owner, "perms": clean_perms(old.get("perms") if perms is None else perms)}
        self.store.setting_set("admins", users)
        self.end_sessions(user)

    def set_access(self, user, owner, perms):
        users = self.users()
        if user not in users:
            raise ValueError("no such admin")
        if not owner and users[user].get("owner") and not any(u.get("owner") for n, u in users.items() if n != user):
            raise ValueError("keep at least one owner")
        users[user] = dict(users[user], owner=bool(owner), perms=clean_perms(perms))
        self.store.setting_set("admins", users)

    def remove(self, user):
        users = self.users()
        if user not in users:
            raise ValueError("no such admin")
        if users[user].get("owner") and not any(u.get("owner") for n, u in users.items() if n != user):
            raise ValueError("keep at least one owner")
        del users[user]
        self.store.setting_set("admins", users)
        self.end_sessions(user)

    def access(self, user):
        """(owner, set of permissions) for a username; unknown users get nothing."""
        u = self.users().get(user or "")
        if not u:
            return False, set()
        return bool(u.get("owner")), set(PERMS) if u.get("owner") else set(clean_perms(u.get("perms")))

    def listing(self):
        return [{"user": n, "owner": bool(u.get("owner")), "perms": clean_perms(u.get("perms")),
                 "created": u.get("created")} for n, u in sorted(self.users().items())]

    def login(self, user, password):
        info = self.users().get(user or "")
        if not _DUMMY:
            _DUMMY.append(hash_password(secrets.token_hex(8)))
        # check a dummy hash for unknown names so a wrong username takes as long as a wrong password
        if not verify_password(password or "", (info or {}).get("hash") or _DUMMY[0]) or not info:
            return None
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        sessions = {k: v for k, v in (self.store.setting("sessions", {}) or {}).items() if v.get("exp", 0) > now}
        sessions[_sid(token)] = {"user": user, "exp": now + SESSION_DAYS * 86400}
        self.store.setting_set("sessions", sessions)
        return token

    def session(self, token):
        """The username for a valid session token, else None."""
        if not token:
            return None
        s = (self.store.setting("sessions", {}) or {}).get(_sid(token))
        if not s or s.get("exp", 0) < time.time() or s.get("user") not in self.users():
            return None
        return s["user"]

    def logout(self, token):
        sessions = self.store.setting("sessions", {}) or {}
        if sessions.pop(_sid(token), None):
            self.store.setting_set("sessions", sessions)

    def end_sessions(self, user):
        sessions = self.store.setting("sessions", {}) or {}
        keep = {k: v for k, v in sessions.items() if v.get("user") != user}
        if keep != sessions:
            self.store.setting_set("sessions", keep)


class _DbSettings:
    """Just the settings table, so the installer can add an admin without starting the web server."""

    def __init__(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, data TEXT)")

    def setting(self, key, default=None):
        row = self.db.execute("SELECT data FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def setting_set(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES(?, ?)", (key, json.dumps(value)))


def clean_perms(perms):
    return [p for p in PERMS if p in (perms or ())]


def _sid(token):
    return hashlib.sha256(token.encode()).hexdigest()


def db_path(cfg_path):
    from .server import DATA_HOME
    cfg = json.load(open(os.path.expanduser(cfg_path), encoding="utf-8-sig"))
    return os.path.expanduser(cfg.get("db", os.path.join(DATA_HOME, "stats.db")))


def set_admin(path, user, password):
    """From the installer or command line: whoever can edit the config files is trusted, so this is an owner."""
    acc = Accounts(_DbSettings(path))
    acc.set_password(user, password, owner=True)
    acc.store.db.close()


def has_admin(path):
    if not os.path.exists(path):
        return False
    store = _DbSettings(path)
    try:
        return bool(store.setting("admins"))
    finally:
        store.db.close()


def main(cfg_path, user=None):
    path = db_path(cfg_path)
    if not user:
        user = input("Admin username [admin]: ").strip() or "admin"
    while True:
        password = getpass.getpass("Password for %s (at least %d characters, hidden): " % (user, MIN_PASSWORD))
        try:
            check_new(user, password)
        except ValueError as exc:
            print("  " + str(exc))
            continue
        if getpass.getpass("Type it again: ") == password:
            break
        print("  The passwords did not match.")
    set_admin(path, user, password)
    print("Admin %s saved. Log in on the Admin tab of the stats page (local network only)." % user)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
