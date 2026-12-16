# LivePositions plugin

LivePositions is an optional AsaApi plugin that adds live player locations and richer events to
Arkhimedes. Without it, the agent can still read events, rosters and positions from the ARK logs
and save files.

## Install

See [Plugin setup](../docs/plugin.md) to install AsaApi and LivePositions on a stopped ARK server
without a server manager. For your own build, pass `--plugin-zip /path/to/LivePositions.zip` to the
plugin installer. The plugin writes `live.json` and `events.jsonl` in its plugin folder; the
Arkhimedes agent reads these by default.

Keep a copy of the previous plugin folder before upgrading. A game update may temporarily make AsaApi
unavailable until it supports the new server build; do not force-load an incompatible plugin.

## Configuration

`config.json` controls which hooks run. The defaults are shown in this repository. Highlights:

| Setting | Default | Adds |
|---|---:|---|
| `IntervalSeconds` | `2` | Live position update frequency |
| `Events` | `true` | Base event collection |
| `CraftingEvents` | `true` | Crafting completion events |
| `KillEvents` | `true` | Player and tame kills/deaths |
| `StructureEvents` | `false` | Structure changes |
| `ResourceTracking` | `true` | Harvest type and location events |
| `BreedingTracking` | `false` | Baby and gestation tracking |
| `TamingTracking` | `false` | Wild-dino torpor and taming progress for enabled tribe overlays |
| `TimeTracking` | `true` | In-game clock and day |
| `WeatherTracking` | `true` | Weather and temperature |
| `PlayerDetails` | `true` | Level, XP, attributes and equipped gear |

Change one option at a time and verify it on your server. Some hooks depend on game/AsaApi internals
and may need to be disabled after an ARK update. Restart the ARK server after changing the config.
Taming tracking is opt-in. It records a wild dino after a player-caused hit increases torpor, then
reports torpor, affinity progress, and a measured ETA after at least two affinity increases. Current
taming effectiveness is not reported because the available fields do not establish a validated
effectiveness calculation; verify it in-game before relying on an estimate.

Crafting counts completions, not output units: ARK's notification can report the whole destination
stack. Crafting without a known player is listed separately. Older crafting events are kept in
storage but excluded from the dashboard's totals because stack sizes cannot be converted reliably
to completions. Update both the dashboard and LivePositions to start recording the new counts.

## Build from source

The project CI builds the plugin on Linux using MSVC under Wine. A first local build downloads
tooling and dependencies, including the Microsoft Visual Studio Build Tools; review the script and
licences before running it.

Requirements: Linux, `wine64`, Python 3, `msitools`, CMake, Ninja, Git, curl and unzip.

```bash
cd plugin
./ci-build.sh
```

The output is in `plugin/dist/LivePositions/`. To make a release archive:

```bash
cd dist
zip -r ../LivePositions.zip LivePositions
```

See [CMakeLists.txt](CMakeLists.txt) and [ci-build.sh](ci-build.sh) for build details.
