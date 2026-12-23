"""Install a stable Arkhimedes release over an install.sh install, with backup and automatic rollback.

The web server downloads and checks the release, then hands over to a copy of this file started with
systemd-run, so the swap, service restart, health check and rollback survive the web server restarting.
Only the standard library is used here because the helper runs outside the installed package."""

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

REPO = "DrMinken/Arkhimedes"
SERVER_UNIT = "arkhimedes-server.service"
KEEP_BACKUPS = 2
HEALTH_SECONDS = 90
VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([0-9]+(?:\.[0-9]+)+)["\']', re.M)


def app_dir():
    return Path(__file__).resolve().parent


def status_path(app=None):
    return (app or app_dir()).parent / "selfupdate.json"


def read_status(app=None):
    try:
        return json.loads(status_path(app).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_status(app, **status):
    path = status_path(app)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(status, t=int(time.time()))), encoding="utf-8")
    os.replace(tmp, path)


def own_unit(pid="self"):
    try:
        cgroup = Path("/proc/%s/cgroup" % pid).read_text()
    except OSError:
        return None
    units = re.findall(r"/([^/\n]+\.service)(?:/|$)", cgroup)
    return units[-1] if units else None


def unavailable(app=None):
    """Why this install can't update itself, or None when it can."""
    app = app or app_dir()
    if (app.parent / ".git").exists():
        return "Arkhimedes runs from a git checkout; update it with git pull"
    if app.parent.name != "app" or own_unit() != SERVER_UNIT:
        return "automatic updates need an install made with install.sh (the %s user service)" % SERVER_UNIT
    if not shutil.which("systemd-run") or not shutil.which("systemctl"):
        return "systemd-run is missing"
    if not os.access(app.parent, os.W_OK):
        return "%s is not writable" % app.parent
    return None


def package_version(folder):
    m = VERSION_RE.search((Path(folder) / "__init__.py").read_text(encoding="utf-8"))
    return m.group(1) if m else None


def extract_package(archive, dest):
    """Unpack <top>/arkhimedes/** (plus <top>/CHANGELOG.md) from a GitHub source tarball, refusing links and path tricks."""
    dest = Path(dest)
    found = False
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            parts = member.name.split("/")
            changelog = len(parts) == 2 and parts[1] == "CHANGELOG.md"
            if changelog and member.isfile():
                parts = [parts[0], "arkhimedes", "CHANGELOG.md"]
            elif len(parts) < 3 or parts[1] != "arkhimedes" or not all(parts[2:]):
                continue
            if any(p in ("..", ".") for p in parts) or member.name.startswith("/") or "\\" in member.name:
                raise ValueError("unsafe path in the release archive: %s" % member.name)
            target = dest.joinpath(*parts[2:])
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                found = found or not changelog
            else:
                raise ValueError("unexpected link or device in the release archive: %s" % member.name)
    if not found:
        raise ValueError("the release archive does not contain the arkhimedes package")


def stage(tag, version, app=None, opener=urllib.request.urlopen):
    """Download the release source for tag into <app>.new and check it is the expected version."""
    app = app or app_dir()
    new = app.parent / (app.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    archive = app.parent / "arkhimedes-release.tar.gz"
    url = "https://github.com/%s/archive/refs/tags/%s.tar.gz" % (REPO, tag)
    req = urllib.request.Request(url, headers={"User-Agent": "Arkhimedes updater"})
    try:
        with opener(req, timeout=60) as r, open(archive, "wb") as out:
            shutil.copyfileobj(r, out)
        new.mkdir()
        extract_package(archive, new)
        got = package_version(new)
        if got != version:
            raise ValueError("release %s contains version %s, expected %s" % (tag, got, version))
        for required in ("server.py", "page.html", "agent.py", "__main__.py"):
            if not (new / required).is_file():
                raise ValueError("release %s is missing arkhimedes/%s" % (tag, required))
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    finally:
        archive.unlink(missing_ok=True)
    return new


def start(tag, version, health_url, app=None, run=subprocess.run):
    """Stage the release and start the detached helper that swaps it in."""
    app = app or app_dir()
    current = package_version(app)
    write_status(app, state="running", current=current, target=version, msg="downloading v%s" % version)
    try:
        stage(tag, version, app)
        helper = app.parent / "selfupdate-helper.py"
        shutil.copyfile(Path(__file__), helper)
        unit = "arkhimedes-selfupdate-%d" % time.time()
        done = run(["systemd-run", "--user", "--collect", "--unit", unit, sys.executable, str(helper), "finish",
                    str(app), version, health_url], capture_output=True, text=True, timeout=30)
        if done.returncode:
            raise RuntimeError("systemd-run failed: %s" % (done.stderr or done.stdout).strip()[-300:])
    except Exception as exc:  # noqa: BLE001 - reported on the admin page
        write_status(app, state="failed", current=current, target=version, msg=str(exc)[:400])
        raise
    write_status(app, state="running", current=current, target=version,
                 msg="installing v%s and restarting Arkhimedes" % version)


def services():
    out = subprocess.run(["systemctl", "--user", "list-units", "--plain", "--no-legend", "--state=active",
                          "arkhimedes-agent@*.service"], capture_output=True, text=True).stdout
    return [SERVER_UNIT] + [line.split()[0] for line in out.splitlines() if line.strip()]


def healthy(url, version, seconds=HEALTH_SECONDS, opener=urllib.request.urlopen, sleep=time.sleep):
    import ssl
    ctx = ssl._create_unverified_context()  # local health check of our own (possibly self-signed) page
    deadline = time.time() + seconds
    while time.time() < deadline:
        sleep(3)
        try:
            kwargs = {"context": ctx} if url.startswith("https:") else {}
            with opener(url, timeout=5, **kwargs) as r:
                if ("v%s" % version).encode() in r.read(200_000):
                    return True
        except OSError:
            pass
    return False


def finish(app, version, health_url, restart=None, check=None):
    """Swap the staged release in, restart, health-check and roll back on failure."""
    app = Path(app)
    new = app.parent / (app.name + ".new")
    current = package_version(app)
    restart = restart or (lambda: subprocess.run(["systemctl", "--user", "restart", *services()], timeout=120))
    check = check or (lambda: healthy(health_url, version))
    backup = app.parent / ("%s.bak-v%s-%s" % (app.name, current, time.strftime("%Y%m%d-%H%M%S")))
    os.rename(app, backup)
    os.rename(new, app)
    restart()
    if check():
        old = sorted(app.parent.glob(app.name + ".bak-v*"), key=lambda p: p.stat().st_mtime)
        for path in old[:-KEEP_BACKUPS]:
            shutil.rmtree(path, ignore_errors=True)
        write_status(app, state="ok", current=version, previous=current, target=version,
                     msg="updated from v%s to v%s" % (current, version))
        return True
    failed = app.parent / ("%s.failed-v%s" % (app.name, version))
    shutil.rmtree(failed, ignore_errors=True)
    os.rename(app, failed)
    os.rename(backup, app)
    restart()
    write_status(app, state="rolled_back", current=current, target=version,
                 msg="v%s did not start within %d s; rolled back to v%s (kept in %s)"
                 % (version, HEALTH_SECONDS, current, failed.name))
    return False


def main(app, version, health_url):
    try:
        return finish(app, version, health_url)
    except Exception as exc:  # noqa: BLE001 - leave a message for the admin page
        write_status(Path(app), state="failed", target=version, msg="install failed: %s" % exc)
        subprocess.run(["systemctl", "--user", "restart", SERVER_UNIT], timeout=120)
        return False


if __name__ == "__main__" and len(sys.argv) == 5 and sys.argv[1] == "finish":
    sys.exit(0 if main(*sys.argv[2:]) else 1)
