# Admin and multi-server

![Admin server and cluster controls](images/admin.webp)

The **Admin** tab is available on the local network to signed-in admins. The first owner account is
created during setup; if setup skipped it, use the command in
[Getting started](getting-started.md#1-install-arkhimedes). Owners can create other accounts and
grant only the permissions each person needs.

## Servers and clusters

Open **Admin → Servers & clusters** to set friendly server names, assign servers to clusters, and
choose which server the kiosk follows by default. Detected ARK cluster IDs are shown when available;
an admin can override them. The header groups servers by cluster, and the split-screen kiosk can
show several servers together.

## History

The **History** tab searches recorded events by text, event type, player and date. On multi-server
installations, search one server, its cluster, or all servers, then use **Export CSV** to download
matching events for a spreadsheet.

## Admin tools

- **Console** shows recent game-server log lines supplied by the agent. Passwords are removed before
  log lines are sent.
- **Mods** lists mods reported by agents and their local status. CurseForge update checks are optional
  and require a CurseForge API key in the server configuration.
- **Visible tabs** controls which tabs appear on the LAN and public page. The public page can also be
  disabled; the Admin tab remains LAN-only.
- **Updates** installs Arkhimedes and ARK server updates; see [When ARK updates](updates.md).
- **Network** checks whether guests outside your network can join; see
  [Letting guests join from outside](#letting-guests-join-from-outside).
- **Tribe pages** controls what each tribe can see and whether individual OBS overlay links are
  enabled. See [OBS overlays](tribe-overlays.md) for link setup and display options.

Admin accounts can be managed under **Admin → Admin users**. The account owner can add admins,
change their permissions, reset passwords or remove accounts. Treat member overlay links as private
credentials: anyone with a link can open that member's overlay.

## Letting guests join from outside

Players on your LAN join directly. Players outside need the ARK **game port** (UDP, `?Port=` in the
launch settings, 7777 by default) forwarded from your router to the ARK machine. ASA needs no other
port. **Admin → Network** shows, for each server:

| Check | What it tells you |
|---|---|
| Game port listening | ARK has the UDP port open on its machine. |
| Public address vs. router address | If they differ, or the router has a `100.64.x.x` address, your provider uses **CGNAT**: no port forward can reach you. Ask for a public IPv4 address, or give guests a VPN such as ZeroTier or Tailscale. A private router address means **double NAT**: forward on both routers. |
| Forwarded to this machine | Port forwards the router reports through UPnP. Forwards you added by hand in the router are usually not listed. |
| RCON exposed | A red warning if the router forwards the RCON port. Remove that forward: RCON is full admin control. |

**Open UDP … with UPnP** asks the router to forward the game port (never RCON) to the ARK machine, and
keeps it open: if the router forgets it, for example after a restart, it is opened again within the
hour. **Stop forwarding with UPnP** removes it. Some routers have UPnP off or only allow certain
ports; then the card shows the router's answer and you add the forward in the router yourself.
Using these buttons needs the **Network check & UPnP** permission.

The page can only look at your own network. ARK answers nothing but a real game connection, so the
final test needs a player outside it: on a phone hotspot, open the ARK console and type
`open <public address>:<game port>` (the card shows the exact line). Never forward RCON or the
Arkhimedes admin port.

The agent runs the check when it starts, every hour, and when you press **Check again**. It looks up
the public address at `https://api.ipify.org`; set `"net_check": false` in the agent config to turn
the network check off.
