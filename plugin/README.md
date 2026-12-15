# LivePositions plugin

LivePositions is an optional AsaApi plugin that adds live player locations and richer events to
Arkhimedes. Without it, the agent can still read events, rosters and positions from the ARK logs
and save files.

## Install

1. Install a version of [AsaApi](https://github.com/ArkServerApi/AsaApi) compatible with your ARK
   server build. In AscendedPanel, enable AsaApi for the instance if the panel offers that setting.
2. Stop the ARK server before installing the plugin.
3. Get `LivePositions.zip` from a project release, or build it using the instructions below.
4. Extract its `LivePositions` folder into:

   ```text
   ShooterGame/Binaries/Win64/ArkApi/Plugins/LivePositions/
   ```

   The folder should contain `LivePositions.dll`, `PluginInfo.json` and `config.json`.
5. Start the server and check the AsaApi/server log for a successful plugin load. The plugin writes
   `live.json` and `events.jsonl` in its plugin folder; the Arkhimedes agent reads these by default.

Keep a copy of the previous plugin folder before upgrading. A game update may temporarily make AsaApi
unavailable until it supports the new server build; do not force-load an incompatible plugin.

## Configuration

`config.json` controls which hooks run. The defaults are shown in this repository. Highlights:

| Setting | Default | Adds |
|---|---:|---|
| `IntervalSeconds` | `2` | Live position update frequency |
| `Events` | `true` | Base event collection |
| `CraftingEvents` | `true` | Crafted item events |
| `KillEvents` | `true` | Player and tame kills/deaths |
| `StructureEvents` | `false` | Structure changes |
| `ResourceTracking` | `true` | Harvest type and location events |
| `BreedingTracking` | `false` | Baby and gestation tracking |
| `TimeTracking` | `true` | In-game clock and day |
| `WeatherTracking` | `true` | Weather and temperature |
| `PlayerDetails` | `true` | Level, XP, attributes and equipped gear |

Change one option at a time and verify it on your server. Some hooks depend on game/AsaApi internals
and may need to be disabled after an ARK update. Restart the ARK server after changing the config.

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
