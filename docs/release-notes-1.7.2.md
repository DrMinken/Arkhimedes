# Arkhimedes 1.7.2

A small follow-up to 1.7.1. It includes all changes since
[Arkhimedes 1.7.1](https://github.com/DrMinken/Arkhimedes/compare/v1.7.1...v1.7.2).
The LivePositions plugin is unchanged; you don't need to reinstall it.

## Improved

- **Check for updates.** Admin → Updates has a **Check for updates** button that asks GitHub right
  away. Before, a new release could take up to 6 hours to show up; the automatic check now runs
  every hour.
- GitHub and Gitea releases now include these release notes as their description instead of an
  empty page.

## Fixed

- Admin → Network showed `${p}` instead of the port number in the "No port forward visible" advice.

## Upgrading

Open **Admin → Updates**, press **Check for updates** and then **Install v1.7.2** (or let automatic
updates do it). Without 1.7.0: run `git pull` in your Arkhimedes folder and then `./install.sh --yes`;
your settings and history are kept. On Windows, run `git pull` and restart the Arkhimedes server and
agent.
