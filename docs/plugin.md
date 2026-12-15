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
| Character body sliders, skin/hair colours and male/female (for the character card, 1.5+) | – | ✅ |
| Map lines up automatically on any (modded) map | uses built-in map list | ✅ reports the map's own GPS settings |
| Tames, deaths, tribes, playtime, dino dex, awards, server health | ✅ | ✅ |

- **AsaApi is not bundled.** It is a separate, free plugin loader for ARK servers
  ([AsaApi on GitHub](https://github.com/ArkServerApi/AsaApi)). Arkhimedes can download it for you.
- **LivePositions is included.** Each Arkhimedes release has a ready-made `LivePositions.zip`; you
  don't have to build anything.
- It only reads game data and writes two small files (`live.json`, `events.jsonl`). It does not change
  gameplay, and players don't need to install anything.

## Requirements

- A running ARK: Survival Ascended dedicated server on Linux (via Proton/Wine) or Windows. The plugin is
  the same file for both.
- AsaApi installed and compatible with the exact current ARK server build.
- Permission for the account running the installer to write to the ARK binaries and plugin folders,
  and for the agent to read the ARK log, save and plugin folders.

AsaApi can lag behind game updates. If ARK won't start with AsaApi after an update, start it without
AsaApi until a compatible release is out; see [When ARK updates](updates.md).

## Install AsaApi and LivePositions

1. Back up the ARK server and any existing plugin files, then **stop ARK**. You do not need a server manager.
2. On Linux, run `./install.sh` (or `./install.sh --agent-only` for a separate website host) and accept
   the AsaApi + LivePositions offer for your server. To install just the plugin and loader, run this
   from the Arkhimedes checkout, replacing the example path with the folder containing `ShooterGame`:

   ```bash
   python3 -m arkhimedes.install_plugin "/path/to/asa-server" --with-asaapi
   ```

   On Windows, see [the PowerShell command](windows.md#6-live-map-plugin-optional).
3. In your existing ARK startup script or service, change **only the executable** from
   `ArkAscendedServer.exe` to `AsaApiLoader.exe` next to it in `ShooterGame/Binaries/Win64`.
   Launch from that `Win64` directory. Keep the same map, arguments, ports, and (on Linux) the
   same Wine/Proton launcher and prefix. The installer does not change your startup files.
4. Start ARK. Check the AsaApi log for `LivePositions` loading and confirm that online players
   move on the Arkhimedes Map tab. If ARK fails to start after a game update, switch back to
   `ArkAscendedServer.exe` until there is a compatible AsaApi release.

The installer installs the loader from the latest stable [official AsaApi release](https://github.com/ArkServerApi/AsaApi/releases)
only if missing. It does not install the other plugins bundled in the AsaApi ZIP or replace an
existing loader. LivePositions goes in `ShooterGame/Binaries/Win64/ArkApi/Plugins/LivePositions/`.
Its existing `config.json` is kept. Update the plugin by rerunning the command without
`--with-asaapi` while ARK is stopped.

If you need a specific compatible AsaApi release, download its ZIP and use `--asaapi-zip /path/to/AsaApi.zip`
instead of `--with-asaapi`. You can also use `--plugin-zip /path/to/LivePositions.zip` to install a
specific [Arkhimedes release](https://github.com/DrMinken/Arkhimedes/releases) or your own build.

## Connect the agent

The agent normally detects the plugin's `live.json` and `events.jsonl` paths from the configured
save directory. The agent runs on the ARK host even if you [host the website separately](getting-started.md#run-the-website-on-a-different-machine).
If you installed the plugin to a non-standard location, set `live_file` and/or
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
