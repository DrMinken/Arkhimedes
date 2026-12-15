<p align="center"><img src="docs/images/logo.svg" alt="Arkhimedes" width="460"></p>

<p align="center"><b>A live map, stats site and TV newsroom for your ARK: Survival Ascended server.</b><br>
Self-hosted · no cloud account · works on LAN and (optionally) on the internet with HTTPS</p>

<p align="center"><img src="docs/images/kiosk-news.webp" alt="Kiosk mode with a breaking news story" width="900"></p>

Arkhimedes watches your ARK server's logs, save files and (optionally) a small server plugin, and
turns them into a web page your whole tribe can open: who is online and where, every tame and death,
dino dex, awards, player profiles with stats and gear, server performance, and a full-screen
*newsroom* for a TV on the wall.

Named after Archimedes, whose spiral is the shape of the ammonite in the logo.

---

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
- Profiles show level, XP, every stat with the points invested, and the gear they're wearing (quality and durability)
- **Awards**: Hall of Fame, Hall of Shame and unlockable badges

**Server health**
- FPS, frame time, lag spikes, save times and dino population, with 24 h charts
- A health light that turns amber or red when the server struggles, or the data goes stale

**Kiosk / newsroom mode** for a TV
- Full-screen live map that follows online players
- **Breaking news** stories with a TV-style wipe for tames, deaths, births, kills, joins…
- Scrolling news ticker, "Did you know?" facts, and today's numbers
- **Kiosk setup** tab: choose exactly which kinds of news pop up and which scroll past

**Easy to run**
- One `./install.sh`: finds your ARK servers, writes the config and starts everything as background services
- Pure Python 3 standard library: no pip, no Node, no database server. The page is one self-contained file.
- Several ARK servers or maps can report to one Arkhimedes site
- LAN-only by default; one switch makes it **public**, with built-in **HTTPS** or behind a reverse proxy

## Screenshots

| | |
|---|---|
| ![Overview](docs/images/overview.webp) **Overview** | ![Live map](docs/images/map.webp) **Live map with fog of war** |
| ![Heat map](docs/images/map-heat.webp) **Heat map** | ![Resources](docs/images/resources.webp) **Resource atlas** |
| ![Dino dex](docs/images/dinos.webp) **Dino dex** | ![Player profile](docs/images/profile.webp) **Player profile** |
| ![Awards](docs/images/awards.webp) **Awards** | ![Server](docs/images/server.webp) **Server health** |
| ![Breeding](docs/images/breeding.webp) **Breeding** | ![Daily](docs/images/daily.webp) **Daily** |
| ![Kiosk](docs/images/kiosk.webp) **Kiosk mode** | ![Kiosk setup](docs/images/kiosksetup.webp) **Kiosk setup** |

*All screenshots use made-up demo players.*

## Quick start

On the Linux machine that runs your ARK server:

```bash
git clone https://github.com/YOUR-USER/Arkhimedes.git
cd Arkhimedes
./install.sh
```

Replace the clone URL with the HTTPS or SSH URL for your own Arkhimedes repository.
The installer asks a few questions (each has a sensible default) and then prints the address of your
page, usually `http://<server-ip>:8791`. That's it.

New to running an ARK server? Start with **[docs/getting-started.md](docs/getting-started.md)**.

| I want to… | Read |
|---|---|
| set up from scratch, step by step | [docs/getting-started.md](docs/getting-started.md) |
| get live positions, the clock/weather, resources, kills and player details | [docs/plugin.md](docs/plugin.md) |
| use a map other than Dragontopia, or add a map picture | [docs/maps.md](docs/maps.md) |
| let friends outside my home see the page, with HTTPS | [docs/public.md](docs/public.md) |
| know what to do when ARK or AsaApi updates | [docs/updates.md](docs/updates.md) |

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
  Only addresses on its allow list may send data, and every upload needs the shared key.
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
| `key` | *(random)* | Shared secret. Agents send it, and the page asks for it before you edit pins or kiosk settings. |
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

## Updating

```bash
cd Arkhimedes && git pull && ./install.sh --yes
```

Your config, history and map pictures are kept. Reload the page in the browser afterwards; the
version badge next to the logo shows which release is running (it's also in the `Server` HTTP header).
The version number lives in `arkhimedes/__init__.py`.
`./install.sh --uninstall` stops and removes the services but keeps your data.

## Development

```bash
python3 -m unittest discover -s tests     # tests (standard library only)
python3 -m arkhimedes server config/server.example.json
```

The plugin builds on Linux with real MSVC under Wine ([msvc-wine](https://github.com/mstorsjo/msvc-wine)),
see [plugin/README.md](plugin/README.md). CI (`.gitea/workflows`, `.github/workflows`) runs the tests,
builds the plugin and attaches `LivePositions.zip` to releases when you push a `v*` tag.

## Credits and licence

- Dino dossiers, descriptions and item icons are fetched at runtime from the
  [ARK Wiki](https://ark.wiki.gg) (CC BY-NC-SA) and cached locally; they are not part of this repository.
- ARK: Survival Ascended is a trademark of Studio Wildcard. This project is not affiliated with or endorsed by Studio Wildcard.
- Live data uses [AsaApi](https://github.com/ArkServerApi/AsaApi).

Arkhimedes is released under the [MIT licence](LICENSE).
