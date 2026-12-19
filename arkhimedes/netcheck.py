"""Network check for the ARK host: is the game port listening, is there CGNAT, what does the router forward?

Runs on the agent machine because it needs the game port and the LAN. Only the standard library is used.
A real reachability test needs a packet from outside the network; ARK only answers an exact engine
handshake, so this reports what it can see and leaves the final test to a player outside."""
import errno
import ipaddress
import re
import socket
import time
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

SSDP = ("239.255.255.250", 1900)
WAN_SERVICES = ("urn:schemas-upnp-org:service:WANIPConnection:2", "urn:schemas-upnp-org:service:WANIPConnection:1",
                "urn:schemas-upnp-org:service:WANPPPConnection:1")
PUBLIC_IP_URL = "https://api.ipify.org"
MAPPING_PREFIX = "Arkhimedes"
CGNAT = ipaddress.ip_network("100.64.0.0/10")


def ports(args, ini=None):
    """Game and RCON port from the ARK command line (ARK's defaults when not given)."""
    ini = ini or {}
    game = re.search(r"[?\s]Port=(\d+)", args or "")
    rcon = re.search(r"[?\s]RCONPort=(\d+)", args or "")
    return int(game.group(1)) if game else 7777, int(rcon.group(1) if rcon else ini.get("rconport") or 27020)


def udp_in_use(port):
    """True when something already holds the UDP port (ARK listening), False when it is free."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", port))
        return False
    except OSError as exc:
        return exc.errno in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", -1), 10048, 10013)
    finally:
        s.close()


def lan_ip(towards="192.168.0.1"):
    """The local address used to reach the router (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((towards, 9))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def public_ip(opener=urllib.request.urlopen, url=PUBLIC_IP_URL):
    with opener(url, timeout=8) as r:
        text = r.read(64).decode("ascii", "replace").strip()
    return str(ipaddress.ip_address(text))


def discover(timeout=3.0):
    """Find the router's UPnP description URL with SSDP, or None."""
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
           "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n").encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(msg, SSDP)
        deadline = time.time() + timeout
        while time.time() < deadline:
            data, _ = s.recvfrom(4096)
            text = data.decode("utf-8", "replace")
            if "InternetGatewayDevice" not in text:
                continue
            m = re.search(r"^location:\s*(\S+)", text, re.I | re.M)
            if m:
                return m.group(1)
    except OSError:
        return None
    finally:
        s.close()
    return None


class Router:
    """Minimal UPnP IGD client: external IP and port mappings."""

    def __init__(self, location, opener=urllib.request.urlopen):
        self.opener = opener
        with opener(location, timeout=5) as r:
            desc = r.read(200000).decode("utf-8", "replace")
        name = re.search(r"<friendlyName>(.*?)</friendlyName>", desc)
        self.name = name.group(1).strip()[:80] if name else "router"
        base = re.match(r"(https?://[^/]+)", location).group(1)
        for service in WAN_SERVICES:
            m = re.search(r"<serviceType>%s</serviceType>.*?<controlURL>(.*?)</controlURL>" % re.escape(service), desc, re.S)
            if m:
                self.service, self.url = service, m.group(1) if m.group(1).startswith("http") else base + m.group(1)
                break
        else:
            raise ValueError("the router has UPnP but no port forwarding service")
        self.host = re.match(r"https?://([^:/]+)", self.url).group(1)

    def call(self, action, **args):
        body = "".join("<%s>%s</%s>" % (k, escape(str(v)), k) for k, v in args.items())
        envelope = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                    's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:%s xmlns:u="%s">%s</u:%s>'
                    '</s:Body></s:Envelope>' % (action, self.service, body, action)).encode()
        req = urllib.request.Request(self.url, envelope, {"Content-Type": 'text/xml; charset="utf-8"',
                                                           "SOAPAction": '"%s#%s"' % (self.service, action)})
        try:
            with self.opener(req, timeout=6) as r:
                text = r.read(100000).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            text = exc.read(100000).decode("utf-8", "replace")
            code = re.search(r"<errorCode>(\d+)</errorCode>", text)
            desc = re.search(r"<errorDescription>(.*?)</errorDescription>", text)
            raise RouterError(int(code.group(1)) if code else exc.code, desc.group(1) if desc else str(exc)) from None
        return dict(re.findall(r"<(New\w+)>(.*?)</New\w+>", text))

    def external_ip(self):
        return self.call("GetExternalIPAddress").get("NewExternalIPAddress") or None

    def mappings(self, limit=64):
        out = []
        for i in range(limit):
            try:
                m = self.call("GetGenericPortMappingEntry", NewPortMappingIndex=i)
            except RouterError:
                break  # 713: index out of range = end of the list
            out.append({"port": int(m.get("NewExternalPort") or 0), "proto": m.get("NewProtocol", ""),
                        "to_port": int(m.get("NewInternalPort") or 0), "to": m.get("NewInternalClient", ""),
                        "desc": m.get("NewPortMappingDescription", "")[:80]})
        return out

    def add(self, port, proto, client, desc):
        self.call("AddPortMapping", NewRemoteHost="", NewExternalPort=port, NewProtocol=proto, NewInternalPort=port,
                  NewInternalClient=client, NewEnabled=1, NewPortMappingDescription=desc, NewLeaseDuration=0)

    def delete(self, port, proto):
        self.call("DeletePortMapping", NewRemoteHost="", NewExternalPort=port, NewProtocol=proto)


class RouterError(Exception):
    def __init__(self, code, text):
        super().__init__("router refused (UPnP error %s: %s)" % (code, text))
        self.code = code


def nat_problem(public, wan):
    """Why guests from outside cannot reach this network directly, or None."""
    if not wan:
        return None
    try:
        addr = ipaddress.ip_address(wan)
    except ValueError:
        return None
    if addr in CGNAT:
        return "cgnat"
    if addr.is_private:
        return "double_nat"
    if public and public != wan:
        return "cgnat"
    return None


def check(args, ini=None, find=discover, router=Router, lookup=public_ip, in_use=udp_in_use):
    """Everything the admin page shows about reaching this ARK server from outside."""
    game, rcon = ports(args, ini)
    out = {"t": int(time.time()), "game_port": game, "rcon_port": rcon, "running": bool(args),
           "listening": in_use(game) if args else False, "lan_ip": None, "public_ip": None, "wan_ip": None,
           "router": None, "upnp": False, "mappings": [], "errors": []}
    try:
        out["public_ip"] = lookup()
    except (OSError, ValueError) as exc:
        out["errors"].append("public address lookup failed: %s" % exc)
    location = find()
    if location:
        try:
            r = router(location)
            out["router"], out["upnp"] = r.name, True
            out["lan_ip"] = lan_ip(r.host)
            out["wan_ip"] = r.external_ip()
            mine = lambda m: m["to"] == out["lan_ip"]  # noqa: E731
            out["mappings"] = [m for m in r.mappings() if mine(m)][:20]
        except (OSError, ValueError, RouterError) as exc:
            out["errors"].append("router: %s" % exc)
    if not out["lan_ip"]:
        out["lan_ip"] = lan_ip()
    out["nat"] = nat_problem(out["public_ip"], out["wan_ip"])
    out["forwarded"] = any(m["proto"] == "UDP" and m["port"] == game and m["to_port"] == game for m in out["mappings"])
    out["rcon_exposed"] = any(m["proto"] == "TCP" and m["to_port"] == rcon for m in out["mappings"])
    return out


def open_port(inst, args, ini=None, find=discover, router=Router):
    """Ask the router (UPnP) to forward the game port to this machine. Never touches RCON."""
    game, _ = ports(args, ini)
    location = find()
    if not location:
        raise RouterError("-", "no UPnP router answered on this network")
    r = router(location)
    r.add(game, "UDP", lan_ip(r.host), "%s %s ARK" % (MAPPING_PREFIX, inst))
    return "UDP %d is now forwarded to this machine by %s" % (game, r.name)


def close_port(args, ini=None, find=discover, router=Router):
    """Remove a forwarding this tool created."""
    game, _ = ports(args, ini)
    location = find()
    if not location:
        raise RouterError("-", "no UPnP router answered on this network")
    r = router(location)
    ours = [m for m in r.mappings() if m["port"] == game and m["proto"] == "UDP"
            and m["desc"].startswith(MAPPING_PREFIX)]
    if not ours:
        return "there is no forwarding made by Arkhimedes for UDP %d" % game
    r.delete(game, "UDP")
    return "the UPnP forwarding for UDP %d was removed" % game
