# Getting started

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
an agent and the optional plugin. Leave the page LAN-only unless you have read
[Public access and HTTPS](public.md). The installer generates a random key and creates user-level
systemd services.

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

For live player locations, the in-game clock/weather, resources and richer events, install AsaApi
(not included, a separate free plugin loader) and the LivePositions plugin (included in every release). Follow [Plugin setup](plugin.md). After restarting ARK, check that
the plugin is loaded and that fresh data appears in the Map tab.

## 4. Add a map picture

The map image is not bundled because ARK map images are game assets. Add an appropriate PNG to
`~/.local/share/arkhimedes/maps/`; see [Maps](maps.md) for naming and calibration.

## Common maintenance

Update the checkout and rerun the installer to update program files while keeping config and data:

```bash
cd Arkhimedes
git pull
./install.sh --yes
```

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
