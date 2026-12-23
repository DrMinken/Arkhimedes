# Running Arkhimedes on Windows

Don't have an ARK server yet? Use the [guided LAN-party setup](getting-started.md#set-up-a-new-ark-server)
instead of setting up the files below by hand.

Arkhimedes is plain Python with no extra packages, so it runs on the same Windows PC as your ARK
server. The website and agent are set up separately below; the optional plugin has a one-command installer.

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

Make a random key (your site's own password, see [The key](configuration.md#the-key)):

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

If the website runs on a different machine, create only the agent config on the ARK PC. Set
`server_url` to the website's real address (not `localhost`) and use the website host's `key`.
Run and schedule only the **agent** commands below. See
[Split setup](getting-started.md#run-the-website-on-a-different-machine) for firewall and HTTPS guidance.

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

1. Back up and stop the ARK server. Install Microsoft's
   [64-bit Visual C++ Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)
   if it is not already installed.
2. In PowerShell, run the installer. It downloads AsaApi if missing and installs LivePositions:

   ```powershell
   cd C:\Arkhimedes
   py -m arkhimedes.install_plugin "C:\asa-server" --with-asaapi
   ```

3. In your usual ARK `.bat` file or shortcut, replace `ArkAscendedServer.exe` with
   `AsaApiLoader.exe` in the same `Win64` directory. Keep the existing arguments. Start ARK through
   the loader and check the AsaApi log for LivePositions. The agent finds `live.json` automatically
   from `save_dir`.

See [plugin.md](plugin.md) for details, and [updates.md](updates.md) for what to do when ARK updates.

## Updating

Stop the two tasks, replace the files in `C:\Arkhimedes` with the new version (or `git pull`) without
touching `config` and `data`, then start the tasks again.

To update ARK itself (the header shows `⬆ ARK update` when Steam has a new build), stop ARK and run
`py -3 -m arkhimedes.update_ark "C:\asa-server"` from `C:\Arkhimedes`.
