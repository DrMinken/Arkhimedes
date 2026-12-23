# Configuration

Everything below can be left as the installer wrote it. These are the settings worth knowing.

The installer writes these files; edit them and run
`systemctl --user restart arkhimedes-server` (or `arkhimedes-agent@<name>`) to apply changes.
Ready-made examples are in [config/](../config/).

## Web server: `~/.config/arkhimedes/server.json`

| Key | Default | Meaning |
|---|---|---|
| `key` | *(random)* | Your site's own password, made up by the installer. See [The key](#the-key). |
| `host` / `port` | `0.0.0.0` / `8791` | Where the page listens. `"port": 0` disables plain HTTP. |
| `allow` | private ranges | Networks allowed to open the page (unless `public`) and to send data |
| `public` | `false` | `true` lets anyone open the page. Uploads still need the allow list and the key. |
| `tls_cert` / `tls_key` / `tls_port` | – / – / `8443` | Built-in HTTPS. See [Public access and HTTPS](public.md). |
| `trusted_proxies` | `[]` | Reverse proxies whose `X-Forwarded-For` header is trusted |
| `db`, `maps_dir`, `species_dir` | under `~/.local/share/arkhimedes` | Where data is kept |
| `maps` | – | Extra maps or calibration overrides. See [Maps](maps.md). |

## Agent: `~/.config/arkhimedes/agent-<name>.json`

| Key | Meaning |
|---|---|
| `server_url` | Address of the Arkhimedes server, e.g. `http://127.0.0.1:8791` |
| `key` | Same as `key` in server.json |
| `instance` | Name of this ARK server as shown on the page |
| `log_dir` | `…/ShooterGame/Saved/Logs` |
| `save_dir` | `…/ShooterGame/Saved/SavedArks/<Map>_WP` |
| `interval` | Seconds between checks (default 15) |
| `positions` | Read positions from the world save (default `true`) |
| `live`, `live_file`, `plugin_events`, `events_file` | Plugin data: on by default, with the files found next to the plugin |
| `start_command`, `stop_command`, `steam_dir` | Let Admin → Updates update ARK. See [Update ARK from the admin page](updates.md#update-ark-from-the-admin-page). |
| `update_check_hours` | How often to compare the ARK build with Steam (default 1; `0` turns it off) |
| `net_check` | `false` turns off the [network check](admin.md#letting-guests-join-from-outside) (default `true`) |

**Kiosk setup** (which news appears on the TV) is stored on the server and edited from the **Kiosk setup** tab.

## The key

The **shared key** is the password your Arkhimedes agent uses to send stats to your website.
The website installer creates it for you in `server.json`. **Shared** means the website and its
agents use the same value; it does not mean you share it with players or other server owners.
It is used for two things:

1. **Agents prove who they are.** The agent puts the key in every upload, so a stranger can't send fake
   deaths or positions to your page. That's why `key` must be the same in `server.json` and every
   `agent-<name>.json`. On one machine the installer copies it for you. On two machines, paste
   the website's key once when setting up the agent.
2. **A spare admin login.** Admin pages normally use admin accounts (see [Admin](admin.md)). The login
   dialog also accepts the key through **Use the shared key instead**, which is handy if you lose
   the owner password.

It is not your ARK server password or a server manager token. Players don't need it. Don't post it, and if it
leaks, put a new random value in all the config files and restart the services.
