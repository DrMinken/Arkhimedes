# Getting started

Starting from scratch? Use the [guided LAN-party setup](#set-up-a-new-ark-server) on Windows or
Linux. If you already have an ARK server, start at [Install Arkhimedes](#1-install-arkhimedes).

## Set up a new ARK server

You need 64-bit Windows or Linux, Python 3.9+, and room for the dedicated server download, updates
and saves. Budget at least 20 GB of free storage and 16 GB of RAM; populated maps may need more.
Run as a regular user, not as administrator/root.

- **Windows:** Install Python and the prerequisites in the [ARK dedicated server guide](https://ark.wiki.gg/wiki/Dedicated_server_setup#Windows).
  Then run `py -3 -m arkhimedes.setup_ark` from your Arkhimedes checkout.
- **Linux:** Install 64-bit Wine, `xvfb`, `xauth` and the 32-bit SteamCMD libraries
  (`lib32gcc-s1` on Debian/Ubuntu). Wine setup varies by distro; ARK does not have a native Linux
  server. Then run `./install.sh --new-server` from your checkout.

Arkhimedes is for **ARK: Survival Ascended** (the Unreal Engine 5 remaster) only, not ARK: Survival
Evolved. The wizard offers every official ASA map shipped with the dedicated server: The Island,
Scorched Earth, The Center, Aberration, Extinction, Astraeos, Ragnarok, Valguero, Lost Colony,
Genesis: Part 1 and Dragontopia. Astraeos, Lost Colony and Dragontopia are paid DLC: the server
downloads them for free, but every player needs to own the map to join.

Choose an official map, server name, player limit, PvE/PvP, and an optional **player join password**.
Players use that password in ARK; it is separate from the ARK admin password and the dashboard's
shared key. The wizard downloads Valve's SteamCMD and the dedicated server anonymously, then sets
the selected map as the startup map. The supported maps come with the dedicated server; you don't
need to find separate downloads. LivePositions and its AsaApi loader are optional.

![LAN setup wizard showing map choices, game settings, optional plugin and auto-start, and the final dashboard URL, ports and config paths](images/lan-setup-demo.webp)

*Demo: Dragontopia, 16 players and PvE. Downloads and startup registration were skipped for the preview.*

The wizard prints your dashboard URL, port numbers, config paths and start command. It does not
open firewall ports or forward your router. For a LAN party, allow the game UDP port and the
dashboard TCP port on the host's LAN firewall. Keep the dashboard's plain HTTP port off the internet.
If you set a join password, enable the password-protected filter when looking for the server in ARK.

**Start and stop:** Use the printed start command to run ARK, the dashboard and the agent together.
If you choose automatic startup, Linux registers a user systemd service (enable user lingering for
startup without login); Windows registers a Task Scheduler task that runs at sign-in. Use either
the service/task or the foreground command, not both. Keep the Arkhimedes checkout in place.
Before stopping, save the world and shut down from the game's admin console when possible,
especially before ending the Windows task. The first world generation can take several minutes.
For long-running Windows servers, open the task's **Settings** and clear **Stop the task if it
runs longer than**. The dashboard and agent write to `arkhimedes.log` in the install folder.

**Change settings:** Stop ARK before editing. The default install folder is `Arkhimedes-LAN` in
your home directory. `config/ark.json` holds the name (`name`), map code (`map`), player cap
(`players`), game port (`game_port`) and the daily restart time (`restart`, `"04:00"` or `"off"`). Before
the daily restart players are warned in game 10, 5 and 1 minutes ahead (over RCON on `rcon_port`, 27020;
don't forward it on your router). Then ARK is saved and stopped, the live world, player profiles and
tribes are zipped to `backups/` (the newest `backups`, 7 by default, are kept), ARK is updated when Steam
has a newer build (`auto_update`), and started again. To restore, stop ARK and unzip a backup into
`ark/ShooterGame/Saved/SavedArks/`. If you change the map, also update `save_dir` in `config/agent.json` to
the matching map's save folder. Under `ark/ShooterGame/Saved/Config/WindowsServer/`,
`GameUserSettings.ini` holds `ServerPVE`, `ServerPassword`, `ServerAdminPassword` and rates;
`Game.ini` holds advanced game rules. Do not share the admin passwords or key. Your world lives in
`ark/ShooterGame/Saved/SavedArks/`; back up `ark/ShooterGame/Saved/` and `config/`.

**Update or resume a failed download:** With ARK stopped, rerun
`python3 -m arkhimedes.setup_ark update` on Linux or `py -3 -m arkhimedes.setup_ark update` on Windows.
For a non-default directory, pass `--folder "/path/to/your/folder"` for every command.
The updater keeps your settings and saves. If a game update breaks AsaApi, set `"plugin": false` in
`config/ark.json` to launch without it until a compatible loader is available.

---

This guide assumes a Linux machine running ARK: Survival Ascended and a user account that can read
the server's log and save folders. Arkhimedes does not need root privileges to run.
Running the ARK server on a Windows PC? Follow [Running on Windows](windows.md) instead.

## 1. Install Arkhimedes

Install Python 3.9 or newer, SQLite support for Python, and systemd. On Debian/Ubuntu:

```bash
sudo apt update
sudo apt install python3 python3-venv sqlite3
```

Clone the repository and run the installer as the same Linux account that owns or can access the ARK
server:

```bash
git clone https://github.com/DrMinken/Arkhimedes.git
cd Arkhimedes
./install.sh
```

The installer asks for a web port, searches common locations for ARK servers, and offers to configure
an agent and install the optional AsaApi loader and LivePositions plugin. Leave the page LAN-only unless you have read
[Public access and HTTPS](public.md). The installer generates a random key and creates user-level
systemd services.

On the first install it also asks for an **admin username and password** for the Admin page (console,
restarts, tribe pages and other admins). Existing logins are kept when you run it again. With `--yes`
this step is skipped; create the login later with:

```bash
PYTHONPATH=~/.local/share/arkhimedes/app python3 -m arkhimedes admin ~/.config/arkhimedes/server.json
```

Running that command for an existing username sets a new password. More admins, each with only the
access you tick, can be added on **Admin → Admin users**.
For server clusters, visible tabs, mod status and history search, see [Admin and multi-server](admin.md).

Open the address printed at the end, typically `http://<server-LAN-IP>:8791/`. If the service should
continue running after you log out, enable user lingering when prompted:

```bash
sudo loginctl enable-linger "$USER"
```

## 2. Check the services

```bash
systemctl --user status arkhimedes-server
systemctl --user status 'arkhimedes-agent@*'
journalctl --user -u arkhimedes-server -f
```

The dashboard may initially be empty. It populates as the agent sees new events and world saves;
historical activity is not reconstructed from before installation.

## 3. Add the live map and detailed tracking (optional)

For live player locations, the in-game clock/weather, resources and richer events, stop ARK and
accept the AsaApi + LivePositions option in `./install.sh`, or install them separately as shown in
[Plugin setup](plugin.md). Start ARK through `AsaApiLoader.exe` and check for live data in the Map tab.

## 4. Add a map picture

The map image is not bundled because ARK map images are game assets. For the official maps and
Dragontopia, the server downloads the picture from the ARK wiki on first use (or run
`python3 -m arkhimedes maps ~/.config/arkhimedes/server.json`). For other maps, add a PNG to
`~/.local/share/arkhimedes/maps/`; see [Maps](maps.md) for naming and calibration.

## Run the website on a different machine

The plugin and agent stay on the **ARK host**. The plugin writes files locally; the agent reads
those files and sends updates to the **website host**. The website host does not need ARK or AsaApi.

1. On the Linux website host, clone Arkhimedes and run `./install.sh --server-only`. Open the
   printed address from the ARK host to confirm it is reachable. If needed, allow the web port
   (default TCP 8791) through the firewall from the ARK machine or your LAN.
2. On the ARK host, clone Arkhimedes and run `./install.sh --agent-only`. Select your ARK installation
   and enter the website's address (for example `http://192.168.1.50:8791`, not `localhost`) and the
   value of `key` from `~/.config/arkhimedes/server.json` **on the website host**. The installer
   hides the key as you enter it. If ARK runs on Windows, set `server_url` and `key` in the
   [Windows agent config](windows.md#3-create-the-config-files) and run only the agent there.
3. If you chose the optional plugin, start ARK through the loader. On the dashboard, check that
   the ARK instance appears; check the agent log if it does not.

You do not need to turn on public viewing to connect an agent on your LAN or VPN. The website's
`allow` list must include the address it sees for the ARK host. Use HTTPS if the agent goes over the
internet; see [Public access and HTTPS](public.md). Never forward the plain HTTP port to the internet.

## Common maintenance

Update the checkout and rerun the installer to update program files while keeping config and data:

```bash
cd Arkhimedes
git pull
./install.sh --yes
```

For split installs, add `--server-only` on the website host or `--agent-only` on the ARK host.
`--agent-only --yes` updates configured agents without prompting, discovering new instances, or
changing the plugin. To change the website URL or shared key, edit the existing agent JSON and restart
its service. Stop ARK before running a plugin update.

To inspect logs:

```bash
journalctl --user -u arkhimedes-server -n 100 --no-pager
journalctl --user -u arkhimedes-agent@<instance> -n 100 --no-pager
```

To stop/remove services without deleting the database or config:

```bash
./install.sh --uninstall
```

See the main [README](../README.md) for configuration and feature details.
