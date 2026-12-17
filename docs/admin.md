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
- **Tribe pages** controls what each tribe can see and whether individual OBS overlay links are
  enabled. See [Personal OBS overlays](tribe-overlays.md) for link setup and display options.

Admin accounts can be managed under **Admin → Admin users**. The account owner can add admins,
change their permissions, reset passwords or remove accounts. Treat member overlay links as private
credentials: anyone with a link can open that member's overlay.
