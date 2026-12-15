# Running Arkhimedes on Windows

Arkhimedes is plain Python with no extra packages, so it runs on the same Windows PC as your ARK
server. There is no installer script for Windows yet. Setup is about 10 minutes of copy and paste.

> The plugin is the same on Windows and Linux. ARK: Survival Ascended servers are Windows programs,
> and Linux hosts run them through Proton/Wine. So `LivePositions.zip` and AsaApi work unchanged.

In the examples Arkhimedes lives in `C:\Arkhimedes` and the ARK server in `C:\asa-server`. Change
those paths to match your PC.

## 1. Install Python

Install Python 3.9 or newer from [python.org](https://www.python.org/downloads/windows/) and tick
**"Add python.exe to PATH"** in the installer. Or, in PowerShell:

```powershell
winget install Python.Python.3.12
```

## 2. Get Arkhimedes

Either download **Code → Download ZIP** on the
[GitHub page](https://github.com/DrMinken/Arkhimedes) and extract it to `C:\Arkhimedes`, or:

```powershell
git clone https://github.com/DrMinken/Arkhimedes.git C:\Arkhimedes
```

## 3. Create the config files

Make a random key (your site's own password, see [The key](../README.md#the-key)):

```powershell
py -c "import secrets; print(secrets.token_urlsafe(24))"
```

Create the folder `C:\Arkhimedes\config` with two files. Notepad works fine.

**`C:\Arkhimedes\config\server.json`**

```json
{
  "key": "PASTE-YOUR-KEY-HERE",
  "port": 8791,
  "db": "C:/Arkhimedes/data/stats.db",
  "maps_dir": "C:/Arkhimedes/data/maps",
  "species_dir": "C:/Arkhimedes/data/species"
}
```

**`C:\Arkhimedes\config\agent-MyServer.json`** (one file per ARK server):

```json
{
  "server_url": "http://127.0.0.1:8791",
  "key": "PASTE-YOUR-KEY-HERE",
  "instance": "MyServer",
  "log_dir": "C:/asa-server/ShooterGame/Saved/Logs",
  "save_dir": "C:/asa-server/ShooterGame/Saved/SavedArks/TheIsland_WP",
  "state": "C:/Arkhimedes/data/agent-MyServer.json"
}
```

- Use **forward slashes** `/` in paths. If you prefer backslashes, they must be doubled (`C:\\asa-server\\…`).
- `save_dir` is the folder holding your `.ark` world save; its name is the map, for example
  `TheIsland_WP`, `ScorchedEarth_WP` or `Dragontopia_WP`.
- `instance` is just the name shown on the page.

## 4. Try it

Open two PowerShell windows:

```powershell
C:\Arkhimedes\windows\arkhimedes.bat server C:\Arkhimedes\config\server.json
```

```powershell
C:\Arkhimedes\windows\arkhimedes.bat agent C:\Arkhimedes\config\agent-MyServer.json
```

Open <http://localhost:8791> in a browser. To open it from other PCs on your network, allow the port in the
firewall from an **administrator** PowerShell:

```powershell
netsh advfirewall firewall add rule name="Arkhimedes" dir=in action=allow protocol=TCP localport=8791
```

Then use `http://<this-PC's-IP>:8791`. Run `ipconfig` to find the IP.

## 5. Start automatically with Windows

When everything works, close the two windows and create two scheduled tasks from an **administrator**
PowerShell. They start at boot and run hidden. Windows asks for your password once
(`/RP *`):

```powershell
schtasks /Create /TN "Arkhimedes server" /SC ONSTART /RU "$env:USERNAME" /RP * /TR "C:\Arkhimedes\windows\arkhimedes.bat server C:\Arkhimedes\config\server.json"
schtasks /Create /TN "Arkhimedes agent MyServer" /SC ONSTART /RU "$env:USERNAME" /RP * /TR "C:\Arkhimedes\windows\arkhimedes.bat agent C:\Arkhimedes\config\agent-MyServer.json"
schtasks /Run /TN "Arkhimedes server"
schtasks /Run /TN "Arkhimedes agent MyServer"
```

You can see, stop or delete them in **Task Scheduler** under *Task Scheduler Library*. By default Windows
stops scheduled tasks after 3 days. Open each task → **Settings** and untick *"Stop the task if it runs
longer than"*.

## 6. Live map plugin (optional)

1. Make sure AsaApi is installed for your server (many server managers have a setting for it, or see
   [AsaApi](https://github.com/ArkServerApi/AsaApi)).
2. Download `LivePositions.zip` from the
   [Releases](https://github.com/DrMinken/Arkhimedes/releases) page and extract it so you get
   `C:\asa-server\ShooterGame\Binaries\Win64\ArkApi\Plugins\LivePositions\LivePositions.dll`.
3. Restart the ARK server. The agent finds the plugin's `live.json` automatically from `save_dir`.

See [plugin.md](plugin.md) for details, and [updates.md](updates.md) for what to do when ARK updates.

## Updating

Stop the two tasks, replace the files in `C:\Arkhimedes` with the new version (or `git pull`) without
touching `config` and `data`, then start the tasks again.
