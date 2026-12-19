# When ARK (or AsaApi) updates

Short version: **ARK always keeps running, and Arkhimedes keeps running.** At worst you lose the *live*
parts (2-second positions, clock/weather, harvests, player details) for a while after a big game update.

## What happens on an update

| Part | Depends on the game version? | On a normal patch | On a major update |
|---|---|---|---|
| Arkhimedes server (web page, history) | No | Keeps working | Keeps working |
| Agent: log events (tames, deaths, joins, tribe log, FPS) | Only on log text | Keeps working | New/changed messages may be missed until the parser is updated |
| Agent: save files (tribes, roster, positions per autosave) | Only on save format | Keeps working | If the format changes, the agent logs `agent roster:` / `agent positions:` errors, skips that part and keeps sending log events |
| AsaApi | **Yes** | May need a compatible release before ARK can start through the loader | Can take longer; may need a new AsaApi release |
| LivePositions plugin | Through AsaApi | Usually no rebuild needed | May need a rebuild against the new AsaApi |

Nothing in Arkhimedes can stop ARK itself from starting. Only AsaApi can, and you can always start ARK
without it.

## Knowing when there is an update

The agent compares the installed ARK build (`steamapps/appmanifest_2430930.acf`) with the newest public
build on Steam every hour (`update_check_hours` in the agent config; `0` turns it off).
**Admin → Updates** shows the installed version and whether Steam has a newer build for each server.
The new version number comes from the official servers; if they haven't updated yet it shows the
Steam build number. **Server changelog** links to Wildcard's official ASA server patch notes for the
update (or for the running version when there is no newer build). If Steam only reports a build ID or
Wildcard hasn't posted matching notes, the link opens the general changelog without claiming a match.

## Update ARK from the admin page

**Admin → Updates** can update each ARK server for you (needs the **Install updates** permission):

- **Update now** – only while nobody is online. The world is saved, ARK is stopped, SteamCMD installs
  the update (AsaApi too, when `AsaApiLoader.exe` is present), and ARK is started again.
- **Force update (5-min countdown)** – players get in-game warnings at 5, 4, 3, 2 and 1 minutes and at
  30 and 10 seconds, then the same steps run.
- **Update automatically when nobody is online** – the web server checks every 10 minutes and queues
  an update when Steam has a newer build, ARK is running and the server is empty. It never updates
  while the player count is unknown, and it waits 6 hours before retrying the same build.

The agent runs the update, so add these keys to that server's agent config
(`~/.config/arkhimedes/agent-<instance>.json`) and restart the agent:

| Key | Needed | What it does |
|---|---|---|
| `start_command` | Yes – turns the buttons on | Starts ARK again after the update, e.g. `systemctl --user start ark-island` |
| `stop_command` | Recommended | Stops ARK cleanly. Without it the agent sends `DoExit` over RCON |
| `steam_dir` | No | SteamCMD folder (default: the one `./install.sh --update-ark` uses) |

If ARK runs under something that restarts it when it exits (a systemd unit with `Restart=always`, a
panel, the LAN wizard's launcher), you **must** set `stop_command` to stop it through that supervisor;
otherwise ARK comes straight back while SteamCMD is updating it. If ARK was not running, it is updated
and left stopped. Progress and the result show on the server's card.

## Updating the ARK server by hand

ARK never updates itself. Stop it first (it saves the world on shutdown), then use one of these:

- **Any server on Linux:** `./install.sh --update-ark` updates every ARK folder used by your agents, or
  give the folder: `./install.sh --update-ark ~/arkserver`. It refuses while ARK is still running, skips
  when already up to date (`--force` validates anyway), and offers to update AsaApi in the same go.
- **Windows:** `py -3 -m arkhimedes.update_ark "C:\asa-server"`.
- **LAN wizard servers** do it automatically at the **daily restart** (default 04:00, the time most
  communities use): players get an on-screen warning 10, 5 and 1 minutes before, then ARK is saved and
  stopped, the world is zipped to `backups/` (the last 7 are kept), ARK is updated if Steam has a newer
  build (AsaApi too, when used), and started again. Change `"restart"` in `config/ark.json` (`"off"`
  disables it; `"auto_update": false` restarts without updating; `"backups": 0` turns backups off).
  By hand: `python3 -m arkhimedes.setup_ark update`.
- **Server panels:** use the panel's update button and restart schedule.
- **Manually:** `steamcmd +force_install_dir <ark folder> +login anonymous +app_update 2430930 validate +quit`

## Checklist after a game update

1. **Update the server** (see above) and start it.
2. **Does it start?**
   - Yes → check the AsaApi log for `LivePositions` loading, and open the Map tab: online players should
     move every 2 seconds. Done.
   - No, or it crashes on start with AsaApi → AsaApi doesn't support this build yet. **Turn AsaApi off for
     the instance** by starting `ArkAscendedServer.exe` instead of `AsaApiLoader.exe`. Everybody can play;
     Arkhimedes keeps tracking from logs and saves.
3. **Wait for AsaApi** to support the new build (watch the
   [AsaApi releases](https://github.com/ArkServerApi/AsaApi/releases) / Discord), install it if a new
   release is needed, then turn AsaApi back on and restart.
4. **If ARK starts with AsaApi but crashes or errors around LivePositions**, disable features one by one in
   `ArkApi/Plugins/LivePositions/config.json` (start with `PlayerDetails`, `BreedingTracking`,
   `StructureEvents`, `ResourceTracking`), or remove the plugin folder. Report it so the plugin can be
   rebuilt.
5. **Check Arkhimedes**: `journalctl --user -u 'arkhimedes-agent@*' -n 50`. Repeated `agent roster:` or
   `agent positions:` errors mean the save format changed; log-based stats keep working meanwhile.

## Rebuilding the plugin for a new AsaApi (maintainers)

1. Change `ASAAPI_VERSION` and `ASAAPI_COMMIT` in [plugin/fetch-deps.sh](../plugin/fetch-deps.sh), and
   `MinApiVersion` in [plugin/PluginInfo.json](../plugin/PluginInfo.json).
2. Delete `plugin/deps/AsaApi*` and build (`plugin/ci-build.sh`), or just push - CI builds it.
3. Test on a server, then bump `__version__` in [arkhimedes/__init__.py](../arkhimedes/__init__.py) and commit.
   From the repository root, push a tag matching that version:
   `git tag "v$(python3 -c 'from arkhimedes import __version__; print(__version__)')" && git push --tags`.
   CI publishes `LivePositions.zip` to the release.
4. With ARK stopped, users rerun the [plugin installer](plugin.md#install-asaapi-and-livepositions).
   It downloads the newest plugin release and keeps their plugin `config.json`. Start ARK through the loader.

## Updating Arkhimedes itself

**Admin → Updates** shows the installed and newest stable release. GitHub is asked once an hour;
press **Check for updates** to ask right away. On a normal `./install.sh` install it can also install
it: press **Install v…**, or tick **Install new stable releases automatically** (only GitHub
releases, never unreleased code). An update:

1. downloads the release source and checks its version,
2. moves the current version aside as a backup (`~/.local/share/arkhimedes/app/arkhimedes.bak-v<version>-<time>`, the last two are kept),
3. restarts the web server and agents – ARK keeps running,
4. checks that the new version answers within 90 seconds; if not, it **rolls back** to the backup,
   restarts again and shows why. A rolled-back version is not tried again automatically.

It only updates the Python app. The LivePositions plugin and the systemd units are not changed; the
release notes say when a release needs `./install.sh` (for example a new plugin build). It is not
available on a git checkout, a Windows install or when the web server doesn't run as
`arkhimedes-server.service` – the card says why. Then update by hand:

```bash
cd Arkhimedes && git pull && ./install.sh --yes
```

`--yes` won't install a missing AsaApi loader, but it does update LivePositions if AsaApi is
present in a combined install. Stop ARK before running it there. On a split setup, use the same
role flag as at install time. Your config, history database and map pictures are kept.
