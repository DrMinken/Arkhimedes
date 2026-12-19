# Arkhimedes 1.7.0

Arkhimedes can now keep itself and your ARK servers up to date from **Admin → Updates**. This release
also adds a new survivor picture on player profiles and a complete OBS overlay guide. It includes all
changes since [Arkhimedes 1.6.0](https://github.com/DrMinken/Arkhimedes/compare/v1.6.0...v1.7.0).
The LivePositions plugin is unchanged; you don't need to reinstall it.

## New

- **Arkhimedes updates itself.** Admin → Updates shows the installed and newest stable release and can
  install it with one click, or automatically when you tick **Install new stable releases
  automatically**. The current version is backed up first, and if the new one doesn't start within
  90 seconds it is rolled back automatically. Only GitHub releases are installed, and ARK keeps
  running. Works on `./install.sh` installs on Linux.
- **ARK server updates from the admin page.** For each server:
  - **Update now** while nobody is online;
  - **Force update** with a 5-minute in-game countdown;
  - **Update automatically when nobody is online**.

  The agent saves the world, stops ARK, updates it with SteamCMD (and AsaApi when installed) and
  starts it again. Turn it on with `start_command` (and usually `stop_command`) in the agent config;
  see [When ARK updates](updates.md#update-ark-from-the-admin-page).
- New **Install updates** admin permission.

## Improved

- ARK and Arkhimedes version details moved from the header and Server tab to Admin → Updates.
- Player profiles show a picture of the survivor built from the player's sex, body sliders, skin,
  hair and eye colours, tinted by the armour they wear. The equipped gear is listed in slots beside
  the picture instead of being drawn over the body. The body comes from the CC0
  [MakeHuman](https://github.com/makehumancommunity/makehuman) base mesh; no game assets are used.
- The README has a new OBS overlay section, and the [overlay guide](tribe-overlays.md) now covers
  adding the Browser Source in OBS step by step, the LAN server overlay, sharing member links outside
  your network, map-only sources, the `server` and `player` options, and troubleshooting, with
  screenshots.

## Upgrading

Run `git pull` in your Arkhimedes folder and then `./install.sh --yes`; your settings and history are
kept. From 1.7.0 on, later releases can be installed from Admin → Updates. On Windows, run `git pull`
and restart the Arkhimedes server and agent.
