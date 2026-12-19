import time
import unittest
from threading import Lock
from types import SimpleNamespace

from arkhimedes import netcheck
from arkhimedes.server import Handler, clean_net, upnp_keep_due

ARGS = "Dragontopia_WP?listen?Port=7780?RCONPort=27020 -NoBattlEye"


class FakeRouter:
    name, host = "Test router", "192.168.1.1"
    maps = []

    def __init__(self, location):
        pass

    def external_ip(self):
        return self.wan

    def mappings(self):
        return self.maps


def run(wan, public, maps=()):
    router = type("R", (FakeRouter,), {"wan": wan, "maps": list(maps)})
    return netcheck.check(ARGS, find=lambda: "http://192.168.1.1/desc.xml", router=router,
                          lookup=lambda: public, in_use=lambda port: port == 7780)


class NetCheckTests(unittest.TestCase):
    def test_reads_ports_from_launch_args_with_ark_defaults(self):
        self.assertEqual(netcheck.ports(ARGS), (7780, 27020))
        self.assertEqual(netcheck.ports("TheIsland_WP?listen"), (7777, 27020))

    def test_spots_cgnat_and_double_nat(self):
        self.assertIsNone(run("89.10.157.173", "89.10.157.173")["nat"])
        self.assertEqual(run("100.70.1.2", "89.10.157.173")["nat"], "cgnat")
        self.assertEqual(run("89.10.157.1", "89.10.157.173")["nat"], "cgnat")
        self.assertEqual(run("192.168.0.20", "89.10.157.173")["nat"], "double_nat")

    def test_only_this_machines_game_port_counts_and_rcon_is_flagged(self):
        lan = netcheck.lan_ip("192.168.1.1")
        other = {"port": 7780, "proto": "UDP", "to_port": 7780, "to": "10.9.9.9", "desc": "x"}
        res = run("1.2.3.4", "1.2.3.4", [other])
        self.assertTrue(res["listening"])
        self.assertFalse(res["forwarded"])
        self.assertEqual(res["mappings"], [])
        mine = [{"port": 7780, "proto": "UDP", "to_port": 7780, "to": lan, "desc": "Arkhimedes Hog3 ARK"},
                {"port": 27020, "proto": "TCP", "to_port": 27020, "to": lan, "desc": "oops"}]
        res = run("1.2.3.4", "1.2.3.4", mine)
        self.assertTrue(res["forwarded"])
        self.assertTrue(res["rcon_exposed"])

    def test_failed_lookups_are_reported_not_raised(self):
        def boom():
            raise OSError("offline")
        res = netcheck.check(ARGS, find=lambda: None, lookup=boom, in_use=lambda port: True)
        self.assertFalse(res["upnp"])
        self.assertIn("offline", res["errors"][0])


class NetServerTests(unittest.TestCase):
    def test_clean_net_drops_unknown_fields_and_bad_values(self):
        net = clean_net({"t": 1797721086, "game_port": 99999, "nat": "evil", "secret": "x", "listening": 1,
                         "mappings": [{"port": 7780, "proto": "UDP", "to_port": 7780, "to": "192.168.1.2"}]})
        self.assertNotIn("secret", net)
        self.assertEqual(net["t"], 1797721086)
        self.assertIsNone(net["game_port"])
        self.assertIsNone(net["nat"])
        self.assertTrue(net["listening"])
        self.assertNotIn("to", net["mappings"][0])
        self.assertIsNone(clean_net("nope"))

    def test_keep_open_only_retries_when_router_lost_it(self):
        st = {"recv": time.time(), "net": {"upnp": True, "listening": True, "forwarded": False}}
        self.assertTrue(upnp_keep_due(st))
        self.assertFalse(upnp_keep_due(st, last=time.time() - 60))
        self.assertFalse(upnp_keep_due({**st, "net": {**st["net"], "forwarded": True}}))
        self.assertFalse(upnp_keep_due({**st, "recv": 0}))

    def test_network_actions_do_not_block_restarts(self):
        settings = {}
        h = Handler.__new__(Handler)
        h.server = SimpleNamespace(status_lock=Lock(), commands={}, status={"A": {"recv": time.time(), "result": None}},
                                   store=SimpleNamespace(setting=lambda k, d=None: settings.get(k, d),
                                                         setting_set=settings.__setitem__))
        h._send = lambda code, body: (code, body)
        self.assertEqual(h._network({"op": "upnp_open", "instance": "A"})[0], 200)
        self.assertEqual(h.server.commands["A"][0]["op"], "upnp_open")
        self.assertIsNone(h.server.status["A"]["result"])
        self.assertEqual(settings["network"]["upnp_keep"], {"A": True})
        h._network({"op": "upnp_close", "instance": "A"})
        self.assertEqual(settings["network"]["upnp_keep"], {})
        self.assertEqual(h._network({"op": "rm -rf", "instance": "A"})[0], 400)


if __name__ == "__main__":
    unittest.main()
