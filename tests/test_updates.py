import io
import os
import shutil
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from arkhimedes import agent, selfupdate
from arkhimedes.server import app_auto_due, ark_auto_due


def tarball(path, files):
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            if data is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))


class AutoDueTests(unittest.TestCase):
    game = {"update": True, "latest": "200"}

    def st(self, **kw):
        return {"recv": time.time(), "can_update": True, "running": True, **kw}

    def test_ark_auto_update_only_when_server_is_known_empty(self):
        self.assertEqual(ark_auto_due("A", self.game, self.st(), 0, {}), "200")
        self.assertIsNone(ark_auto_due("A", self.game, self.st(), None, {}))
        self.assertIsNone(ark_auto_due("A", self.game, self.st(), 2, {}))
        self.assertIsNone(ark_auto_due("A", self.game, self.st(recv=time.time() - 3600), 0, {}))
        self.assertIsNone(ark_auto_due("A", self.game, self.st(can_update=False), 0, {}))
        self.assertIsNone(ark_auto_due("A", {"update": False, "latest": "200"}, self.st(), 0, {}))
        busy = self.st(result={"id": "a1", "ok": None, "t": time.time()})
        self.assertIsNone(ark_auto_due("A", self.game, busy, 0, {}))

    def test_ark_auto_update_does_not_retry_same_build_quickly(self):
        now = time.time()
        self.assertIsNone(ark_auto_due("A", self.game, self.st(), 0, {"A": {"target": "200", "t": now - 60}}, now))
        self.assertEqual(ark_auto_due("A", self.game, self.st(), 0, {"A": {"target": "199", "t": now}}, now), "200")
        self.assertEqual(ark_auto_due("A", self.game, self.st(), 0,
                                      {"A": {"target": "200", "t": now - 7 * 3600}}, now), "200")

    def test_app_auto_update_skips_failed_or_rolled_back_release(self):
        rel = {"update_available": True, "tag": "v1.7.0", "latest": "1.7.0"}
        self.assertIsNone(app_auto_due({"app_auto": False}, rel, None))
        self.assertEqual(app_auto_due({"app_auto": True}, rel, None), "1.7.0")
        for state in ("running", "failed", "rolled_back"):
            self.assertIsNone(app_auto_due({"app_auto": True}, rel, {"target": "1.7.0", "state": state}))
        self.assertEqual(app_auto_due({"app_auto": True}, rel, {"target": "1.6.9", "state": "failed"}), "1.7.0")


class UpdateEndpointTests(unittest.TestCase):
    def test_ark_update_is_queued_only_for_an_able_reporting_agent(self):
        from threading import Lock
        from arkhimedes.server import Handler
        h = Handler.__new__(Handler)
        h.server = SimpleNamespace(store=SimpleNamespace(setting=lambda k, d=None: d), status_lock=Lock(),
                                   commands={}, status={"A": {"recv": time.time(), "can_update": False}})
        h._send = lambda code, body: (code, body)
        code, body = h._updates({"op": "ark_update", "instance": "A", "force": True})
        self.assertEqual(code, 409)
        self.assertIn("start_command", body["error"])
        h.server.status["A"]["can_update"] = True
        self.assertEqual(h._updates({"op": "ark_update", "instance": "A", "force": True})[0], 200)
        self.assertEqual(h.server.commands["A"][0]["op"], "ark_update")
        self.assertTrue(h.server.commands["A"][0]["force"])
        code, body = h._updates({"op": "ark_update", "instance": "A"})
        self.assertEqual(code, 409)
        self.assertIn("already in progress", body["error"])


class SelfUpdateTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_extract_takes_only_the_package_and_refuses_tricks(self):
        good = self.dir / "good.tar.gz"
        tarball(good, {"Arkhimedes-1.7.0/arkhimedes/__init__.py": b"__version__ = '1.7.0'\n",
                       "Arkhimedes-1.7.0/CHANGELOG.md": b"## 1.7.0", "Arkhimedes-1.7.0/README.md": b"x"})
        selfupdate.extract_package(good, self.dir / "out")
        self.assertEqual(sorted(os.listdir(self.dir / "out")), ["CHANGELOG.md", "__init__.py"])
        for files in ({"t/arkhimedes/../../evil": b"x"}, {"t/arkhimedes/link": None}, {"t/README.md": b"x"},
                      {"t/CHANGELOG.md": b"x"}):
            bad = self.dir / "bad.tar.gz"
            tarball(bad, files)
            with self.assertRaises(ValueError):
                selfupdate.extract_package(bad, self.dir / "bad")
        self.assertFalse((self.dir / "evil").exists())

    def make(self, name, version):
        path = self.dir / "app" / name
        path.mkdir(parents=True)
        (path / "__init__.py").write_text("__version__ = %r\n" % version)
        return path

    def test_finish_rolls_back_when_new_version_is_unhealthy(self):
        app = self.make("arkhimedes", "1.6.0")
        self.make("arkhimedes.new", "1.7.0")
        restarts = []
        self.assertFalse(selfupdate.finish(app, "1.7.0", "http://x", restart=lambda: restarts.append(1),
                                           check=lambda: False))
        self.assertEqual(selfupdate.package_version(app), "1.6.0")
        self.assertEqual(selfupdate.package_version(app.parent / "arkhimedes.failed-v1.7.0"), "1.7.0")
        self.assertEqual(len(restarts), 2)
        self.assertEqual(selfupdate.read_status(app)["state"], "rolled_back")

    def test_finish_keeps_backup_when_healthy(self):
        app = self.make("arkhimedes", "1.6.0")
        self.make("arkhimedes.new", "1.7.0")
        self.assertTrue(selfupdate.finish(app, "1.7.0", "http://x", restart=lambda: None, check=lambda: True))
        self.assertEqual(selfupdate.package_version(app), "1.7.0")
        self.assertEqual(len(list(app.parent.glob("arkhimedes.bak-v1.6.0-*"))), 1)
        self.assertEqual(selfupdate.read_status(app)["state"], "ok")


class AgentArkUpdateTests(unittest.TestCase):
    def run_update(self, players, force):
        said, reports, ran = [], [], []
        reply = "No Players Connected" if not players else "\n".join(
            "%d. P%d, 000%d" % (i, i, i) for i in range(players))

        def command(port, password, text, timeout=10):
            said.append(text)
            return reply if text == "ListPlayers" else "ok"
        running = [True]

        def run(args, **kw):
            ran.append(args)
            if args[-1] == "stop":
                running[0] = False
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        cfg = {"ark_root": "/nonexistent", "start_command": "svc start", "stop_command": "svc stop"}
        with patch.object(agent, "game_args", lambda c: "args" if running[0] else ""), \
                patch.object(agent, "rcon_settings", lambda c: (27020, "pw")), \
                patch.object(agent, "save_world", lambda c, say, timeout=180: None), \
                patch.object(agent, "installed_build", lambda c: {"build": "1"}), \
                patch("arkhimedes.rcon.command", command), patch("subprocess.run", run), \
                patch("arkhimedes.update_ark.app_update", lambda root, steam: None):
            agent.ark_update(cfg, lambda msg, ok=None: reports.append((msg, ok)), force=force, sleep=lambda s: None)
        return said, reports, ran

    def test_refuses_with_players_online_unless_forced(self):
        said, reports, ran = self.run_update(2, False)
        self.assertEqual(reports[-1][1], False)
        self.assertIn("2 players online", reports[-1][0])
        self.assertEqual(ran, [])

    def test_force_counts_down_then_stops_updates_and_starts(self):
        said, reports, ran = self.run_update(1, True)
        warnings = [s for s in said if s.startswith("Broadcast")]
        self.assertEqual(len(warnings), len(agent.FORCE_WARNINGS))
        self.assertIn("5 minutes", warnings[0])
        self.assertEqual(ran, [["svc", "stop"], ["svc", "start"]])
        self.assertTrue(reports[-1][1], reports)


class ReleaseCheckTests(unittest.TestCase):
    def test_check_for_updates_skips_the_hourly_cache_but_not_more_than_once_a_minute(self):
        from threading import Lock
        from arkhimedes import server
        state = {"checking": False, "checked_at": time.time() - 600}
        with patch("arkhimedes.server.threading.Thread") as thread:
            server.start_github_release_check(state, Lock())
            thread.assert_not_called()
            server.start_github_release_check(state, Lock(), force=True)
            thread.assert_called_once()
            state.update(checking=False, checked_at=time.time() - 10)
            server.start_github_release_check(state, Lock(), force=True)
            thread.assert_called_once()


class ChangelogTests(unittest.TestCase):
    def test_every_release_has_notes_and_the_page_can_read_them(self):
        import sys
        from arkhimedes import __version__, server
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import release_notes
        text = server.changelog_text()
        self.assertIn(__version__, list(release_notes.sections(text))[:1])
        body = release_notes.notes("v" + __version__, text, "https://x/")
        self.assertTrue(body)
        self.assertNotIn("](docs/", body)


if __name__ == "__main__":
    unittest.main()
