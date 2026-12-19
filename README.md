<p align="center"><img src="docs/images/logo.svg" alt="Arkhimedes" width="460"></p>

<p align="center"><b>A live map, stats site and TV newsroom for your ARK: Survival Ascended server.</b><br>
Self-hosted · no cloud account · works on LAN and (optionally) on the internet with HTTPS</p>

<p align="center"><img src="docs/images/kiosk-news.webp" alt="Kiosk mode with a breaking news story" width="900"></p>

Arkhimedes watches your ARK server's logs, save files and (optionally) a small server plugin, and
turns them into a web page your whole tribe can open: who is online and where, every tame and death,
dino dex, awards, player profiles with stats and gear, server performance, and a full-screen
*newsroom* for a TV on the wall.

Named after Archimedes, whose spiral is the shape of the ammonite in the logo.
Made for LAN parties too: put the live map and newsroom on a shared screen while everyone plays.

---

## Quick start

Arkhimedes is for **ARK: Survival Ascended** (the Unreal Engine 5 game) only, not ARK: Survival
Evolved. Pick the path that matches you:

### 🆕 Set up a new ARK server (LAN party ready)

No ARK server yet? One guided setup installs the dedicated server **and** Arkhimedes. You choose the
map, server name, player limit, PvE/PvP and an optional join password; it downloads SteamCMD and the
server, then prints the dashboard address, firewall ports and where every config file lives.

**Linux** (needs 64-bit Wine, `xvfb`, `xauth` and `lib32gcc-s1`):

```bash
git clone https://github.com/DrMinken/Arkhimedes.git
cd Arkhimedes
./install.sh --new-server
```

**Windows** (needs [Python 3](https://www.python.org/downloads/) and Git):

```bat
git clone https://github.com/DrMinken/Arkhimedes.git
cd Arkhimedes
py -3 -m arkhimedes.setup_ark
```

Every official ASA map is offered: The Island, Scorched Earth, The Center, Aberration, Extinction,
Astraeos, Ragnarok, Valguero, Lost Colony, Genesis: Part 1 and Dragontopia. Paid DLC maps
(Astraeos, Lost Colony, Dragontopia) cost nothing for the server, but every player must own them.

<p align="center"><img src="docs/images/lan-setup-demo.webp" alt="The new-server setup wizard: map choice, settings, download and the final dashboard address" width="760"></p>

Full walkthrough: [Set up a new ARK server](docs/getting-started.md#set-up-a-new-ark-server).

### ➕ Add Arkhimedes to an existing ARK server

Already running ASA (with or without a server manager)? Arkhimedes only reads it; your game settings
stay as they are.

**Linux**, on the machine that runs ARK:

```bash
git clone https://github.com/DrMinken/Arkhimedes.git
cd Arkhimedes
./install.sh
```

The installer finds your ARK servers, asks a few questions (each has a sensible default), can install
the optional AsaApi + LivePositions plugin, and prints your page address, usually
`http://<server-ip>:8791`.

**Windows**: follow **[docs/windows.md](docs/windows.md)** (a few config lines and one launcher), then
optionally add the live-map plugin with
`py -m arkhimedes.install_plugin "C:\asa-server" --with-asaapi`.

**Website on another machine**: run `./install.sh --server-only` on the website host and
`./install.sh --agent-only` on the ARK host. See [Split setup](docs/getting-started.md#run-the-website-on-a-different-machine).

| I want to… | Read |
|---|---|
| set up from scratch, step by step | [docs/getting-started.md](docs/getting-started.md) |
| run it on a Windows PC | [docs/windows.md](docs/windows.md) |
| manage admin accounts, servers, clusters, history and tabs | [docs/admin.md](docs/admin.md) |
| get live positions, the clock/weather, resources, kills and player details | [docs/plugin.md](docs/plugin.md) |
| put events, a mini map and breeding/taming progress on a stream with OBS | [docs/tribe-overlays.md](docs/tribe-overlays.md) |
| use another map, or add a map picture | [docs/maps.md](docs/maps.md) |
| let friends outside my home see the page, with HTTPS | [docs/public.md](docs/public.md) |
| know what to do when ARK or AsaApi updates | [docs/updates.md](docs/updates.md) |
| let guests outside my network join the ARK server | [docs/admin.md](docs/admin.md#letting-guests-join-from-outside) |
| see what's new in Arkhimedes 1.7.1 | [docs/release-notes-1.7.1.md](docs/release-notes-1.7.1.md) |


## Features

**Live world map**
- Live player positions every 2 seconds, with what each player is riding, their zone and temperature
- Sleeping (offline) players and every tamed dino, as species badges that never overlap
- In-game clock, day, dawn/dusk/night tint and weather (rain, snow, fog, storms, heat waves)
- **Fog of war**: realistic drifting clouds that clear as your tribe explores
- **Heat map**: where everyone (or one player) spends their time, for any period
- Pan, zoom, pinch, GPS grid, and "show on map" links from everywhere
- Works on any map: the plugin reports the map's own GPS settings, so even modded maps line up

**Resources**
- Records where players actually harvest metal, crystal, obsidian, oil, pearls, sulfur, element…
- Nearby harvests merge into persistent 25 m markers, so the map turns into a real resource atlas

**Dinos, breeding and tribes**
- Dino dex: one card per tamed species, with dossier art, alive/tamed/lost counts, best level and what killed them
- Every individual tame: level, who tamed it, rider, GPS, or what killed it
- Babies and pregnancies with growth progress
- Tribe pages: members, tames alive, losses and favourite species

**Players**
- Deaths, kills, tames, crafts, sessions and playtime per player
- Profiles put status and totals in a compact header, with last known location and recent activity alongside level, XP, stats, and equipped gear (including quality and durability)
- A character card draws each survivor's body shape and colours with their armour in place, an estimated height on a cm/feet ruler, and a dodo for scale (needs LivePositions 1.5)
- The character card shows a picture of the survivor drawn from that player's sex, body sliders, skin, hair and eye colours, tinted by the armour they wear, with the equipped gear in slots beside it (head, cape, chest, gloves, legs and boots). The body is built from the [MakeHuman](https://github.com/makehumancommunity/makehuman) CC0 base mesh and drawn in the browser, so no game assets and no libraries.
- **Awards**: Hall of Fame, Hall of Shame and unlockable badges

**Server health**
- FPS, frame time, severe frame stalls (>1 s), save times and dino population, with 24 h charts
- A health light that turns amber or red when the server struggles, or the data goes stale

**Admin and multi-server**
- Admin accounts with permissions, server controls, configurable tabs, mod management and map downloads
- Group servers into clusters; search and export recorded history across a server, cluster or all servers
- Network check: see whether guests outside your LAN can join (port forward, CGNAT, exposed RCON), with optional UPnP forwarding of the game port; see [docs/admin.md](docs/admin.md#letting-guests-join-from-outside)

**OBS stream overlay**
- Transparent OBS Browser Source with sliding event cards, a player-centred mini map with GPS, and live breeding and wild-taming progress
- A LAN overlay for the whole server, and private per-member links that tribe admins switch on feature by feature
- Display options in the URL: map-only circle or square, sides, size, card duration, sound and which events to show

**Kiosk / newsroom mode** for a TV
- Full-screen live map that follows online players
- Split-screen view for multiple servers, grouped by cluster
- **Breaking news** stories with a TV-style wipe for tames, deaths, births, kills, joins…
- Scrolling news ticker, "Did you know?" facts, and today's numbers
- **Kiosk setup** tab: choose exactly which kinds of news pop up and which scroll past

**Easy to run**
- One `./install.sh`: finds your ARK servers, writes the config and starts everything as background services
- Pure Python 3 standard library: no pip, no Node, no database server. The page is one self-contained file.
- Several ARK servers or maps can report to one Arkhimedes site
- LAN-only by default; one switch makes it **public**, with built-in **HTTPS** or behind a reverse proxy

## OBS overlay

Streaming or recording? Add Arkhimedes as an OBS **Browser Source** on top of your game capture.
New tames, births, deaths and arrivals slide in as cards, a mini map follows the player, and boxes
show the tribe's babies and wild tames in progress. Everything else stays transparent.

<p align="center"><img src="docs/images/overlay-personal.webp" alt="A personal OBS overlay: breeding progress, a mini map with GPS, event cards and the taming tracker over a game scene" width="900"></p>

1. **LAN streamers:** open **Kiosk setup** and click **Copy server overlay link**.
   **Tribe members:** an admin enables personal overlays under **Admin → Tribe pages** and copies the
   member's private link.
2. In OBS: **Sources → + → Browser**, paste the link, set the size to **1920 × 1080**, and keep the
   source above the game capture.
3. Optionally add display options to the link, for example `&mapc=circle&coords=true` for a round
   map on its own, or `&side=left&scale=1.2`.

<table><tr>
<td align="center" valign="top"><img src="docs/images/overlay-map-circle.webp" alt="Map-only circular overlay centred on the player" width="300"><br><b>Map-only source</b> (<code>mapc=circle</code>)</td>
<td align="center" valign="top"><img src="docs/images/overlay-admin.webp" alt="Admin settings for a tribe's personal overlay features and member links" width="300"><br><b>Admin: overlay access per tribe and member</b></td>
</tr></table>

Full guide with all URL options and troubleshooting: [docs/tribe-overlays.md](docs/tribe-overlays.md).

## Screenshots

| | |
|---|---|
| ![Player profile with equipped gear, stats, last known location and recent activity](docs/images/player-profile.webp) **Player profile** | ![Server health, ARK version, patch notes and performance charts](docs/images/server.webp) **Server health** |
| ![Overview](docs/images/overview.webp) **Overview** | ![Live map](docs/images/map.webp) **Live map with fog of war** |
| ![Heat map](docs/images/map-heat.webp) **Heat map** | ![Resources](docs/images/resources.webp) **Resource atlas** |
| ![Dino dex](docs/images/dinos.webp) **Dino dex** | ![Awards](docs/images/awards.webp) **Awards** |
| ![Breeding](docs/images/breeding.webp) **Breeding** | ![Daily](docs/images/daily.webp) **Daily** |
| ![Kiosk Workshop story grouping repeated crafting completions by item](docs/images/kiosk.webp) **Kiosk mode: Workshop story** | ![Kiosk setup](docs/images/kiosksetup.webp) **Kiosk setup** |
| ![Admin view for managing server names and clusters](docs/images/admin.webp) **Admin & clusters** | ![Searchable event history with CSV export](docs/images/history.webp) **History** |
| ![Split-screen kiosk showing multiple servers in a cluster](docs/images/kiosk-split.webp) **Clustered split-screen kiosk** | |

*All screenshots use made-up demo players.*

## What you need (and what's included)

| | Included? | Needed? |
|---|---|---|
| **Arkhimedes** (agent, web server, page) | ✅ this repository | Yes. Needs Python 3.9+, nothing else to install |
| **LivePositions plugin** | ✅ ready-made `LivePositions.zip` on the [Releases](https://github.com/DrMinken/Arkhimedes/releases) page | No, optional, but it powers the *live* map |
| **[AsaApi](https://github.com/ArkServerApi/AsaApi)** (the plugin loader for ARK servers) | ❌ not included, it's a separate free project | Only if you want the plugin |
| **A map picture** | ❌ game art can't be shared | No, the map works without one, see [docs/maps.md](docs/maps.md) |

**Without the plugin** you still get tames, deaths, tribes, players, playtime, dino dex, awards,
server performance and positions from each autosave.
**With AsaApi + LivePositions** you also get player positions every 2 seconds, the in-game clock and
weather, resource harvest locations, kills, breeding progress, and player level/stats/gear.
No ARK server manager is required. The installer can download AsaApi from its maintainers and install
LivePositions; you then start ARK through `AsaApiLoader.exe` with your usual settings.

## How it works

```
 ARK server machine                                        any machine (can be the same one)
┌──────────────────────────────────────────┐              ┌───────────────────────────────┐
│ ARK: Survival Ascended                   │              │ arkhimedes server             │
│  ├─ logs, save files ────────────┐       │   HTTP POST  │  ├─ SQLite history (stats.db) │
│  └─ LivePositions plugin         │       │  (with key)  │  ├─ web page + JSON API       │──▶ browsers, TVs
│      (optional) ─ live.json ─────┤       │ ───────────▶ │  └─ optional HTTPS            │
│                     events.jsonl ┤       │              └───────────────────────────────┘
│ arkhimedes agent ◀───────────────┘       │
└──────────────────────────────────────────┘
```

- **Agent** (`python3 -m arkhimedes agent`): one per ARK server. It reads the server's logs and save files,
  plus the plugin's `live.json` and `events.jsonl` when present, and sends new events to the server.
- **Server** (`python3 -m arkhimedes server`): stores everything in SQLite and serves the page and API.
  Only addresses on its allow list may send data, and every upload needs the key (see below).
- **LivePositions plugin** (optional, [AsaApi](https://github.com/ArkServerApi/AsaApi)): adds live positions,
  the in-game clock and weather, harvests, kills, breeding and player details. Without it you still get
  everything that can be read from logs and saves: tames, deaths, tribes, playtime, performance, and
  positions from each autosave.

## Configuration

The installer writes these files; edit them and run
`systemctl --user restart arkhimedes-server` (or `arkhimedes-agent@<name>`) to apply changes.
Ready-made examples are in [config/](config/).

**`~/.config/arkhimedes/server.json`**

| Key | Default | Meaning |
|---|---|---|
| `key` | *(random)* | Your site's own password, made up by the installer. See [The key](#the-key). |
| `host` / `port` | `0.0.0.0` / `8791` | Where the page listens. `"port": 0` disables plain HTTP. |
| `allow` | private ranges | Networks allowed to open the page (unless `public`) and to send data |
| `public` | `false` | `true` lets anyone open the page. Uploads still need the allow list and the key. |
| `tls_cert` / `tls_key` / `tls_port` | – / – / `8443` | Built-in HTTPS. See [docs/public.md](docs/public.md). |
| `trusted_proxies` | `[]` | Reverse proxies whose `X-Forwarded-For` header is trusted |
| `db`, `maps_dir`, `species_dir` | under `~/.local/share/arkhimedes` | Where data is kept |
| `maps` | – | Extra maps or calibration overrides. See [docs/maps.md](docs/maps.md). |

**`~/.config/arkhimedes/agent-<name>.json`**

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

**Kiosk setup** (which news appears on the TV) is stored on the server and edited from the **Kiosk setup** tab.

### The key

The **shared key** is the password your Arkhimedes agent uses to send stats to your website.
The website installer creates it for you in `server.json`. **Shared** means the website and its
agents use the same value; it does not mean you share it with players or other server owners.
It is used for two things:

1. **Agents prove who they are.** The agent puts the key in every upload, so a stranger can't send fake
   deaths or positions to your page. That's why `key` must be the same in `server.json` and every
   `agent-<name>.json`. On one machine the installer copies it for you. On two machines, paste
   the website's key once when setting up the agent.
2. **Admin actions on the page.** Viewing is open to everyone allowed in. Editing map pins or the kiosk
   setup asks for the key once, and the browser remembers it.

It is not your ARK server password or a server manager token. Players don't need it. Don't post it, and if it
leaks, put a new random value in all the config files and restart the services.

## Updating

```bash
cd Arkhimedes && git pull && ./install.sh --yes
```

Your config, history and map pictures are kept. Reload the page in the browser afterwards; the
version badge next to the logo shows which release is running (it's also in the `Server` HTTP header).
In **Admin → Updates**, the dashboard checks GitHub Releases every hour (or when you press
**Check for updates**) and can install a new stable release for you, by hand or automatically. It keeps a backup and rolls back if the new version doesn't start.
For a split setup, repeat the role flag you originally used. Stop ARK before updating its plugin.
The version number lives in `arkhimedes/__init__.py`.
`./install.sh --uninstall` stops and removes the services but keeps your data.

**Updating ARK itself:** **Admin → Updates** shows the running version, Steam build, and changelog for
each server. With `start_command` (and usually `stop_command`) in the agent config it can also update
ARK there: right away when nobody is online, with a 5-minute in-game countdown, or automatically when
the server is empty. By hand: stop ARK, then run `./install.sh --update-ark` (it also offers to update AsaApi). LAN wizard servers warn players, back up the world and restart daily at 04:00
and update themselves then. See [docs/updates.md](docs/updates.md).

## Development

```bash
python3 -m unittest discover -s tests     # tests (standard library only)
python3 -m arkhimedes server config/server.example.json
```

The plugin builds on Linux with real MSVC under Wine ([msvc-wine](https://github.com/mstorsjo/msvc-wine)),
see [plugin/README.md](plugin/README.md). CI (`.gitea/workflows`, `.github/workflows`) runs the tests,
builds the plugin and attaches `LivePositions.zip` to releases when you push a `v*` tag.

## Credits and licence

- Dino dossiers, descriptions, item icons and map pictures are fetched at runtime from the
  [ARK Wiki](https://ark.wiki.gg) (CC BY-NC-SA) and cached locally; they are not part of this repository.
- ARK: Survival Ascended is a trademark of Studio Wildcard. This project is not affiliated with or endorsed by Studio Wildcard.
- Live data uses [AsaApi](https://github.com/ArkServerApi/AsaApi).

Arkhimedes is released under the [MIT licence](LICENSE).
