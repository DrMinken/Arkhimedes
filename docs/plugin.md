# LivePositions and AsaApi setup

The web app and agent work without a plugin, using events and positions available in ARK's log and
save files. The optional LivePositions plugin adds a frequent live map, map GPS calibration, the
in-game clock/weather, harvest locations, and additional player, breeding and kill details.

## Do I need it? Is AsaApi included?

| | Without plugin | With AsaApi + LivePositions |
|---|---|---|
| Player positions on the map | from each world autosave | **every 2 seconds**, plus what they ride, zone and temperature |
| In-game clock, day, weather, fog of war that clears as you fly | – | ✅ |
| Resource atlas (where metal, crystal, oil… was harvested) | – | ✅ |
| Kills, breeding progress, player level, stats and gear | – | ✅ |
| Map lines up automatically on any (modded) map | uses built-in map list | ✅ reports the map's own GPS settings |
| Tames, deaths, tribes, playtime, dino dex, awards, server health | ✅ | ✅ |

- **AsaApi is not included.** It is a separate, free plugin loader for ARK servers
  ([AsaApi on GitHub](https://github.com/ArkServerApi/AsaApi)). Some server managers, for example
  AscendedPanel, can install and enable it with one setting. Otherwise follow AsaApi's own install guide.
- **LivePositions is included.** Each Arkhimedes release has a ready-made `LivePositions.zip`; you
  don't have to build anything.
- It only reads game data and writes two small files (`live.json`, `events.jsonl`). It does not change
  gameplay, and players don't need to install anything.

## Requirements

- A running ARK: Survival Ascended dedicated server on Linux (via Proton/Wine) or Windows. The plugin is
  the same file for both.
- AsaApi installed and compatible with the exact current ARK server build.
- Permission for the account running Arkhimedes to read the ARK log, save and plugin folders.

AsaApi can lag behind game updates. If ARK won't start with AsaApi after an update, start it without
AsaApi until a compatible release is out; see [When ARK updates](updates.md).

## Install the plugin

1. Back up the ARK server and its current AsaApi plugin folder.
2. In your server manager (for example AscendedPanel), enable AsaApi for the correct instance.
3. Stop the ARK server before copying files.
4. Download `LivePositions.zip` from the [Releases](https://github.com/DrMinken/Arkhimedes/releases) page, or build it as described in
   [plugin/README.md](../plugin/README.md).
5. Extract the `LivePositions` folder beneath:

   ```text
   <server>/ShooterGame/Binaries/Win64/ArkApi/Plugins/LivePositions/
   ```

6. Confirm the directory contains `LivePositions.dll`, `PluginInfo.json` and `config.json`.
   Preserve your existing `config.json` when updating the DLL.
7. Start the server and inspect the AsaApi log for the plugin's load message and map GPS values.

The installer can copy the plugin when it detects an AsaApi plugin directory and has a release
archive available. It does not install AsaApi itself. The ARK server must be restarted to load a
new plugin DLL.

## Connect the agent

The installer normally detects the plugin's `live.json` and `events.jsonl` paths from the configured
save directory. If you installed the plugin to a non-standard location, set `live_file` and/or
`events_file` in `~/.config/arkhimedes/agent-<instance>.json`, then restart the agent:

```bash
systemctl --user restart arkhimedes-agent@<instance>
```

The agent needs read access to those files. Check its logs if data is not arriving:

```bash
journalctl --user -u arkhimedes-agent@<instance> -f
```

Live position data expires after a short interval; when the plugin is not sending, the map can fall
back to positions parsed from world saves.

## Tune features

Edit the plugin's `config.json` while the server is stopped, then start the server and validate the
change. See the options and defaults in [plugin/README.md](../plugin/README.md). Keep experimental
hooks disabled if they cause errors or performance problems; changing tracking options cannot
recover events that were never recorded.
