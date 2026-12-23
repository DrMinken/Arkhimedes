# Changelog

All notable changes to Arkhimedes, newest first. Install a new release from **Admin → Updates**, or
run `git pull` and `./install.sh --yes`; your settings and history are kept. The
[LivePositions plugin](docs/plugin.md) only needs reinstalling when a release says so.

## 1.7.3 – 2026-12-23

### New

- **Changelog on the Admin page.** Click **changelog** on the Arkhimedes card in Admin → Updates to
  read every release, newest first, without leaving Arkhimedes. The installed version is marked.
- **One changelog for every release.** `CHANGELOG.md` now covers every version back to 1.1.0, and
  the GitHub release pages are filled in from it automatically.

### Improved

- **README.** A clearer front page: highlights with screenshots, one install path, and features
  grouped so they are easier to scan.
- **Configuration docs.** Every `server.json` and agent setting is now in
  [docs/configuration.md](docs/configuration.md).

## 1.7.2 – 2026-12-20

### Improved

- **Check for updates.** Admin → Updates has a **Check for updates** button that asks GitHub right
  away. Before, a new release could take up to 6 hours to show up; the automatic check now runs
  every hour.
- GitHub releases now include the release notes as their description.

### Fixed

- Admin → Network showed `${p}` instead of the port number in the "No port forward visible" advice.

## 1.7.1 – 2026-12-20

### New

- **Can guests from outside join?** For each server, **Admin → Network** checks that ARK is listening
  on its game port, finds your public address, spots CGNAT and double NAT, and lists the port
  forwards the router reports for this machine. It ends with a clear verdict, what to do next, and a
  step-by-step test for a friend outside your network (`open <public address>:<port>` in the ARK
  console). See [Letting guests join from outside](docs/admin.md#letting-guests-join-from-outside).
- **Open the game port with UPnP.** One button asks the router to forward the ARK game port (UDP) to
  the ARK machine and keeps it open, even after the router restarts. Another button removes it. Only
  the game port is ever forwarded, never RCON.
- **RCON warning.** A red warning appears if the router forwards the RCON port to the machine.
- New **Network check & UPnP** admin permission.

The agent runs the check at start, every hour and when you press **Check again**. It looks up your
public address at `api.ipify.org`; set `"net_check": false` in the agent config to turn it off.

## 1.7.0 – 2026-12-19

### New

- **Arkhimedes updates itself.** Admin → Updates shows the installed and newest stable release and
  installs it with one click, or automatically. The current version is backed up first and restored
  if the new one doesn't start within 90 seconds. ARK keeps running. Works on `./install.sh` installs
  on Linux.
- **ARK server updates from the admin page:** **Update now** while nobody is online, **Force update**
  with a 5-minute in-game countdown, or **Update automatically when nobody is online**. The agent
  saves the world, stops ARK, updates it with SteamCMD (and AsaApi when installed) and starts it
  again. Turn it on with `start_command` in the agent config; see
  [When ARK updates](docs/updates.md#update-ark-from-the-admin-page).
- New **Install updates** admin permission.

### Improved

- ARK and Arkhimedes version details moved from the header and Server tab to Admin → Updates.
- Player profiles show a picture of the survivor built from the player's sex, body sliders, skin,
  hair and eye colours, tinted by the armour they wear, with the equipped gear in slots beside it.
  The body comes from the CC0 [MakeHuman](https://github.com/makehumancommunity/makehuman) base mesh;
  no game assets are used.
- New OBS overlay section in the README, and a step-by-step [overlay guide](docs/tribe-overlays.md)
  with screenshots.

## 1.6.0 – 2026-12-17

### New

- Admin sign-in and user accounts, with permissions, server controls, configurable tab visibility,
  mod management and map downloads. The installer creates the first admin account.
- Server clusters and searchable activity history, with server, cluster, player, event-type and
  date filters plus CSV export.
- Split-screen kiosk mode for several servers, grouped by cluster.
- Personal tribe OBS overlays with member-specific links and admin-controlled map, event, breeding
  and wild-taming information.
- Optional LivePositions wild-dino taming tracking, with progress and an estimated finish time.

### Improved

- Personal overlays clear a member's map and notifications when they go offline.
- The dashboard checks GitHub Releases for newer stable versions and links to the release notes.
- ARK build checks show when a newer server build is available and link to the official patch notes.
- Crafting totals count completed crafts rather than the stack size they land in.
- Performance charts only mark a severe frame stall when a frame takes longer than one second.
- New header with an account button, modern data tables and admin side panels.
- Refreshed setup, admin, map, overlay and update guides and demo screenshots.

## 1.5.2 – 2026-12-15

### Improved

- Player profiles are easier to scan: location and recent activity sit beside the character card,
  and the summary is more compact.
- Refreshed player profile, server and kiosk screenshots.

### Fixed

- GitHub release builds of the LivePositions plugin.

## 1.5.1 – 2026-12-15

### Improved

- Character card: three-column layout, cape on the shoulder, Ranger skin icons, and empty body chips
  are hidden.
- Item pictures fall back to `<name> Skin.png` on the wiki; rate-limited lookups are no longer
  remembered as missing.

## 1.5.0 – 2026-12-15

### New

- **Character card** on player profiles: body outline with armour, an estimated height on a cm/feet
  ruler, and a dodo for scale. Needs LivePositions 1.5, which sends sex, body sliders and skin and
  hair colours per player.

## 1.4.2 – 2026-12-15

### Improved

- Kiosk Workshop stories group crafts per item ("Metal Ingot ×71"), showing the top three items and
  "N more" instead of repeating the item name for every craft.

## 1.4.1 – 2026-12-15

### Fixed

- Crafting records from plugins older than 1.2.0 are converted to single completions instead of
  deleted ("Unknown" crafters become unattributed). New stack-size events from outdated plugins are
  still refused.

## 1.4.0 – 2026-12-15

### New

- LAN wizard servers enable RCON and warn players 10, 5 and 1 minutes before the daily restart.
- Nightly world backups: the world, player profiles and tribes are zipped to `backups/` before the
  update check; the newest 7 are kept.
- The Server tab links the ASA patch notes that match the running game version.

### Improved

- HTML and JSON responses are gzipped: the summary poll drops from about 77 KB to 13 KB and the page
  from 128 KB to 42 KB.
- Removed the old ARK Stats install migration.

## 1.3.0 – 2026-12-15

### New

- The agent reports the installed ARK build and version every hour and compares it with Steam's
  newest build. A header badge shows the running version, or "ARK update vX → vY" with steps on the
  Server tab.
- `./install.sh --update-ark` (or `python -m arkhimedes.update_ark`) updates any ASA folder with
  SteamCMD, refuses while ARK runs, and can refresh AsaApi.
- LAN wizard servers restart daily (04:00 by default): they save, update ARK and AsaApi when needed,
  and start again.

## 1.2.0 – 2026-12-15

### New

- **Guided ARK LAN server setup** (`./install.sh --new-server`) that installs the dedicated server and
  Arkhimedes together, plus a plugin installer for AsaApi and LivePositions.
- Every official ASA map in the setup wizard, including Astraeos, Lost Colony, Genesis: Part 1 and
  Dragontopia, with paid DLC maps marked.
- Installers with a banner, a settings summary and check-mark progress lines.

### Improved

- LivePositions counts crafting completions instead of the merged stack size. Older stack-size records
  are left out of totals, and unattributed station crafts are listed separately.
- The README starts with new-server and existing-server setup.

## 1.1.1 – 2026-12-15

### New

- **Windows support:** UTF-8 file handling (configs may have a BOM), a `windows/arkhimedes.bat`
  launcher and a step-by-step [Windows guide](docs/windows.md).

### Improved

- The README explains what's included (LivePositions is, AsaApi isn't), what the plugin adds and what
  the key is for.
- The page key prompt no longer assumes a Linux path.

## 1.1.0 – 2026-12-15

First public release.

- Stats server and agent using only the Python standard library, and a single-file web page.
- LivePositions AsaApi plugin with automatic map calibration.
- Kiosk/newsroom mode with configurable news, fog of war, heat map and resource atlas.
- Installer with public mode and HTTPS.
- Guides for getting started, the plugin, maps, public access and game updates.
