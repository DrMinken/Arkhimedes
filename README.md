<p align="center"><img src="docs/images/logo.svg" alt="Arkhimedes" width="460"></p>

<p align="center"><b>A live map, stats site and TV newsroom for your ARK: Survival Ascended server.</b><br>
Self-hosted · no cloud account · LAN first, public with HTTPS when you want it</p>

<p align="center">
  <a href="https://github.com/DrMinken/Arkhimedes/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/DrMinken/Arkhimedes?style=flat-square&color=2ee6a8&label=release"></a>
  <a href="https://github.com/DrMinken/Arkhimedes/actions/workflows/ci.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/DrMinken/Arkhimedes/ci.yml?branch=main&style=flat-square&label=tests"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3776ab?style=flat-square">
  <img alt="No dependencies" src="https://img.shields.io/badge/dependencies-none-2ee6a8?style=flat-square">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-blue?style=flat-square"></a>
</p>

<p align="center">
  <a href="#-install">Install</a> ·
  <a href="#-highlights">Highlights</a> ·
  <a href="#-all-features">All features</a> ·
  <a href="#-obs-overlay">OBS overlay</a> ·
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-documentation">Docs</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center"><img src="docs/images/kiosk-news.webp" alt="Kiosk mode with a breaking news story" width="900"></p>

Arkhimedes watches your ARK server's logs, save files and (optionally) a small server plugin, and
turns them into a web page your whole tribe can open: who is online and where, every tame and death,
a dino dex, awards, player profiles with stats and gear, server health, and a full-screen
*newsroom* for the TV on the wall. Made for LAN parties too: put the live map on a shared screen while
everyone plays.

<sub>Named after Archimedes, whose spiral is the shape of the ammonite in the logo.</sub>

## ✨ Highlights

<table>
<tr>
<td width="33%" valign="top"><img src="docs/images/thumbs/map.webp" width="100%" alt="Live map with fog of war"><br><b>🗺️ Live world map</b><br>Players every 2 seconds, tames, weather, fog of war and a heat map.</td>
<td width="33%" valign="top"><img src="docs/images/thumbs/player-profile.webp" width="100%" alt="Player profile"><br><b>🧍 Player profiles</b><br>Level, stats, gear, a picture of the survivor, deaths, kills and playtime.</td>
<td width="33%" valign="top"><img src="docs/images/thumbs/dinos.webp" width="100%" alt="Dino dex"><br><b>🦖 Dino dex & breeding</b><br>Every tame, every loss, babies growing up and wild tames in progress.</td>
</tr>
<tr>
<td valign="top"><img src="docs/images/thumbs/kiosk-split.webp" width="100%" alt="Split-screen kiosk"><br><b>📺 Kiosk newsroom</b><br>Breaking news, a ticker and live maps for one or many servers.</td>
<td valign="top"><img src="docs/images/thumbs/overlay-personal.webp" width="100%" alt="OBS overlay"><br><b>🎥 OBS overlay</b><br>Event cards, a mini map and taming progress on your stream.</td>
<td valign="top"><img src="docs/images/thumbs/admin.webp" width="100%" alt="Admin page"><br><b>🛡️ Admin & updates</b><br>Accounts, clusters, one-click updates for Arkhimedes and ARK, network check.</td>
</tr>
</table>

## 🚀 Install

Arkhimedes is for **ARK: Survival Ascended** (the Unreal Engine 5 game). Choose your starting point:

| | You have | Run |
|---|---|---|
| 🆕 | **No ARK server yet** (Linux) | `./install.sh --new-server` |
| ➕ | **An ARK server already** (Linux) | `./install.sh` |
| 🪟 | **Windows** | new server: `py -3 -m arkhimedes.setup_ark`; existing: [docs/windows.md](docs/windows.md) |

Start by downloading Arkhimedes:

```bash
git clone https://github.com/DrMinken/Arkhimedes.git
cd Arkhimedes
```

<details open>
<summary><b>🆕 Set up a new ARK server (LAN party ready)</b></summary>

One guided setup installs the dedicated server **and** Arkhimedes. You choose the map, server name,
player limit, PvE/PvP and an optional join password. It downloads SteamCMD and the server, then
prints the dashboard address, firewall ports and where every config file lives.

```bash
./install.sh --new-server          # Linux: needs 64-bit Wine, xvfb, xauth and lib32gcc-s1
py -3 -m arkhimedes.setup_ark      # Windows: needs Python 3 and Git
```

Every official ASA map is offered: The Island, Scorched Earth, The Center, Aberration, Extinction,
Astraeos, Ragnarok, Valguero, Lost Colony, Genesis: Part 1 and Dragontopia. Paid DLC maps
(Astraeos, Lost Colony, Dragontopia) cost nothing for the server, but every player must own them.

<p align="center"><img src="docs/images/lan-setup-demo.webp" alt="The new-server setup wizard: map choice, settings, download and the final dashboard address" width="760"></p>

Full walkthrough: [Set up a new ARK server](docs/getting-started.md#set-up-a-new-ark-server).
</details>

<details>
<summary><b>➕ Add Arkhimedes to an existing ARK server</b></summary>

Arkhimedes only reads your server; your game settings stay as they are. With or without a server
manager, run this on the machine that runs ARK:

```bash
./install.sh
```

The installer finds your ARK servers, asks a few questions (each has a sensible default), can install
the optional AsaApi + LivePositions plugin, and prints your page address, usually
`http://<server-ip>:8791`.

**Windows:** follow [docs/windows.md](docs/windows.md) (a few config lines and one launcher), then
optionally add the live-map plugin with
`py -m arkhimedes.install_plugin "C:\asa-server" --with-asaapi`.
</details>

<details>
<summary><b>🖥️ Run the website on another machine</b></summary>

Run `./install.sh --server-only` on the website host and `./install.sh --agent-only` on the ARK host.
See [Split setup](docs/getting-started.md#run-the-website-on-a-different-machine).
</details>

### What you need

| | Included? | Needed? |
|---|---|---|
| **Arkhimedes** (agent, web server, page) | ✅ this repository | Yes. Python 3.9+, nothing else to install |
| **LivePositions plugin** | ✅ `LivePositions.zip` on the [Releases](https://github.com/DrMinken/Arkhimedes/releases) page | Optional, but it powers the *live* map |
| **[AsaApi](https://github.com/ArkServerApi/AsaApi)** (plugin loader for ARK servers) | ❌ separate free project; the installer can fetch it | Only for the plugin |
| **A map picture** | ❌ game art can't be shared | No, see [docs/maps.md](docs/maps.md) |

**Without the plugin** you get tames, deaths, tribes, players, playtime, the dino dex, awards, server
performance and positions from each autosave. **With AsaApi + LivePositions** you also get positions
every 2 seconds, the in-game clock and weather, harvest locations, kills, breeding and taming
progress, and player level, stats and gear. Start ARK through `AsaApiLoader.exe` with your usual
settings.

## 🧭 All features

<details>
<summary><b>🗺️ Live world map</b></summary>

- Live player positions every 2 seconds, with what each player is riding, their zone and temperature
- Sleeping (offline) players and every tamed dino, as species badges that never overlap
- In-game clock, day, dawn/dusk/night tint and weather (rain, snow, fog, storms, heat waves)
- **Fog of war**: drifting clouds that clear as your tribe explores
- **Heat map**: where everyone (or one player) spends their time, for any period
- **Resource atlas**: where players harvest metal, crystal, obsidian, oil, pearls, sulfur, element…,
  merged into lasting 25 m markers
- Pan, zoom, pinch, GPS grid, and "show on map" links everywhere
- Works on any map: the plugin reports the map's own GPS settings, so even modded maps line up
</details>

<details>
<summary><b>🦖 Dinos, breeding and tribes</b></summary>

- Dino dex: one card per tamed species, with dossier art, alive/tamed/lost counts, best level and what killed them
- Every individual tame: level, who tamed it, rider, GPS, or what killed it
- Babies and pregnancies with growth progress, and wild tames in progress with an estimated finish
- Tribe pages: members, tames alive, losses and favourite species
</details>

<details>
<summary><b>🧍 Players</b></summary>

- Deaths, kills, tames, crafts, sessions and playtime per player
- Profiles with level, XP, stats, last known location, recent activity and equipped gear (quality and durability)
- A picture of each survivor drawn from their sex, body sliders, skin, hair and eye colours, tinted
  by the armour they wear, with gear slots beside it. Built from the CC0
  [MakeHuman](https://github.com/makehumancommunity/makehuman) base mesh; no game assets
- **Awards**: Hall of Fame, Hall of Shame and unlockable badges
</details>

<details>
<summary><b>📺 Kiosk / newsroom mode for a TV</b></summary>

- Full-screen live map that follows online players
- Split-screen view for several servers, grouped by cluster
- **Breaking news** stories with a TV-style wipe for tames, deaths, births, kills, joins…
- Scrolling news ticker, "Did you know?" facts, and today's numbers
- **Kiosk setup** tab: choose which kinds of news pop up and which scroll past
</details>

<details>
<summary><b>🛡️ Admin, updates and server health</b></summary>

- Admin accounts with permissions, server controls, configurable tabs, mod management and map downloads
- Clusters, plus searchable history with CSV export across a server, cluster or all servers
- **Updates**: install new Arkhimedes releases with one click or automatically (with automatic
  rollback), and update ARK when nobody is online or after a 5-minute countdown
- **Network check**: can outside guests join? Port forward, CGNAT and exposed-RCON checks, with
  optional UPnP forwarding of the game port
- Server health: FPS, frame time, frame stalls, save times and dino population with 24 h charts, and
  a health light that turns amber or red
</details>

<details>
<summary><b>⚙️ Easy to run</b></summary>

- One `./install.sh`: finds your ARK servers, writes the config and starts everything as background services
- Pure Python 3 standard library: no pip, no Node, no database server. The page is one self-contained file
- Several ARK servers or maps can report to one Arkhimedes site
- LAN-only by default; one switch makes it **public**, with built-in **HTTPS** or behind a reverse proxy
</details>

## 🎥 OBS overlay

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

## 📸 Screenshots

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

## 📚 Documentation

| I want to… | Read |
|---|---|
| set up from scratch, step by step | [Getting started](docs/getting-started.md) |
| run it on a Windows PC | [Windows](docs/windows.md) |
| get live positions, clock and weather, resources, kills and player details | [The plugin](docs/plugin.md) |
| manage admins, servers, clusters, history and tabs | [Admin](docs/admin.md) |
| let guests outside my network join the ARK server | [Letting guests join](docs/admin.md#letting-guests-join-from-outside) |
| put events and a mini map on my stream | [OBS overlays](docs/tribe-overlays.md) |
| use another map, or add a map picture | [Maps](docs/maps.md) |
| let friends outside my home see the page, with HTTPS | [Public access](docs/public.md) |
| know what to do when ARK or AsaApi updates | [Updates](docs/updates.md) |
| change settings, or understand the key | [Configuration](docs/configuration.md) |
| see what changed in each version | [Changelog](CHANGELOG.md) |

## 🔄 Updating

The easy way: **Admin → Updates → Check for updates → Install**. Arkhimedes keeps a backup and rolls
back if the new version doesn't start. You can also tick automatic updates. By hand:

```bash
cd Arkhimedes && git pull && ./install.sh --yes
```

Your config, history and map pictures are kept; for a split setup, repeat the role flag you used.
`./install.sh --uninstall` removes the services but keeps your data.

**ARK itself:** Admin → Updates shows each server's version, Steam build and changelog, and can update
ARK when nobody is online, after a 5-minute in-game countdown, or automatically. By hand: stop ARK and
run `./install.sh --update-ark`. See [Updates](docs/updates.md).

## 🔧 How it works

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
  Only addresses on its allow list may send data, and every upload needs [the key](docs/configuration.md#the-key).
- **LivePositions plugin** (optional, [AsaApi](https://github.com/ArkServerApi/AsaApi)): adds live positions,
  the in-game clock and weather, harvests, kills, breeding and player details. Without it you still get
  everything that can be read from logs and saves: tames, deaths, tribes, playtime, performance, and
  positions from each autosave.

Settings for all three are described in [Configuration](docs/configuration.md).

## 🧰 Development

```bash
python3 -m unittest discover -s tests     # tests (standard library only)
python3 -m arkhimedes server config/server.example.json
```

The plugin builds on Linux with real MSVC under Wine ([msvc-wine](https://github.com/mstorsjo/msvc-wine)),
see [plugin/README.md](plugin/README.md). CI runs the tests, builds the plugin and publishes a release with `LivePositions.zip` and the
[changelog](CHANGELOG.md) entry when you push a `v*` tag.

## 📜 Credits and licence

- Dino dossiers, descriptions, item icons and map pictures are fetched at runtime from the
  [ARK Wiki](https://ark.wiki.gg) (CC BY-NC-SA) and cached locally; they are not part of this repository.
- ARK: Survival Ascended is a trademark of Studio Wildcard. This project is not affiliated with or endorsed by Studio Wildcard.
- Live data uses [AsaApi](https://github.com/ArkServerApi/AsaApi).

Arkhimedes is released under the [MIT licence](LICENSE).
