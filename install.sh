#!/usr/bin/env bash
# Arkhimedes installer (Linux, systemd user services; no root needed).
#   ./install.sh               interactive install / update
#   ./install.sh --yes         accept every default (unattended)
#   ./install.sh --uninstall   stop and remove the services (keeps your data and config)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/arkhimedes"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/arkhimedes"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
YES=0
c_b=$'\e[1m'; c_g=$'\e[32m'; c_y=$'\e[33m'; c_r=$'\e[31m'; c_0=$'\e[0m'
say()  { echo "${c_b}==>${c_0} $*"; }
ok()   { echo "  ${c_g}✓${c_0} $*"; }
warn() { echo "  ${c_y}!${c_0} $*"; }
die()  { echo "${c_r}error:${c_0} $*" >&2; exit 1; }
ask() { # ask "question" default -> REPLY
  if [ "$YES" = 1 ]; then REPLY="$2"; return; fi
  read -r -p "  $1 [${2}]: " REPLY </dev/tty || true; REPLY="${REPLY:-$2}"
}
yesno() { # yesno "question" y|n
  ask "$1 (y/n)" "$2"; [[ "$REPLY" =~ ^[Yy] ]]
}
json_get() { python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$1" "$2" 2>/dev/null || true; }

uninstall() {
  say "Stopping Arkhimedes services"
  for u in $(systemctl --user list-units --all --plain --no-legend 'arkhimedes-*' | awk '{print $1}'); do
    systemctl --user disable --now "$u" || true
  done
  rm -f "$UNITS/arkhimedes-server.service" "$UNITS/arkhimedes-agent@.service"
  systemctl --user daemon-reload
  ok "Removed services. Data ($DATA) and config ($CONF) were kept; delete them yourself if you want."
  exit 0
}

for a in "$@"; do
  case "$a" in
    -y|--yes) YES=1 ;;
    --uninstall) uninstall ;;
    -h|--help) sed -n 2,5p "$0"; exit 0 ;;
    *) die "unknown option $a" ;;
  esac
done

# ---------------------------------------------------------------- requirements
say "Checking requirements"
command -v python3 >/dev/null || die "python3 is required (sudo apt install python3)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die "Python 3.9 or newer is required"
python3 -c 'import sqlite3' || die "Python's sqlite3 module is missing (sudo apt install libsqlite3-0)"
command -v systemctl >/dev/null || die "systemd is required for the background services"
ok "python $(python3 -c 'import platform;print(platform.python_version())'), systemd"

# ---------------------------------------------------------------- migrate an old "arkstats" install
OLD_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/arkstats"
OLD_DATA="${XDG_DATA_HOME:-$HOME/.local/share}/arkstats"
if [ -d "$OLD_CONF" ] && [ ! -e "$CONF/server.json" ]; then
  say "Found an older ARK Stats install - moving it to Arkhimedes"
  for u in $(systemctl --user list-units --all --plain --no-legend 'arkstats-*' | awk '{print $1}'); do
    systemctl --user disable --now "$u" 2>/dev/null || true
  done
  mkdir -p "$CONF" "$DATA" "$HOME/.local/state/arkhimedes"
  for f in "$OLD_CONF"/*.json; do
    sed "s#/arkstats/#/arkhimedes/#g" "$f" > "$CONF/$(basename "$f")"
  done
  for d in stats.db stats.db-wal stats.db-shm maps species; do
    [ -e "$OLD_DATA/$d" ] && [ ! -e "$DATA/$d" ] && mv "$OLD_DATA/$d" "$DATA/"
  done
  [ -d "$HOME/.local/state/arkstats" ] && cp -rn "$HOME/.local/state/arkstats/"* "$HOME/.local/state/arkhimedes/" 2>/dev/null || true
  rm -f "$UNITS/arkstats-server.service" "$UNITS/arkstats-agent@.service"
  ok "Moved config, database, maps and species cache (old program files left in $OLD_DATA)"
fi

# ---------------------------------------------------------------- program files
say "Installing program files to $DATA/app"
mkdir -p "$DATA/app" "$DATA/maps" "$CONF" "$UNITS"
rm -rf "$DATA/app/arkhimedes.new"
cp -r "$REPO_DIR/arkhimedes" "$DATA/app/arkhimedes.new"
find "$DATA/app/arkhimedes.new" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$DATA/app/arkhimedes"; mv "$DATA/app/arkhimedes.new" "$DATA/app/arkhimedes"
ok "installed $(git -C "$REPO_DIR" describe --tags --always 2>/dev/null || echo 'from folder')"

# ---------------------------------------------------------------- web server config
if [ -f "$CONF/server.json" ]; then
  ok "keeping existing $CONF/server.json"
  KEY="$(json_get "$CONF/server.json" key)"
  PORT="$(json_get "$CONF/server.json" port)"; PORT="${PORT:-8791}"
else
  say "Web page settings"
  ask "Port for the web page" 8791; PORT="$REPLY"
  PUBLIC=false
  echo "  The page shows player names, positions and tribes. By default only your home network can see it."
  if yesno "Let anyone on the internet view it (you still need port forwarding / HTTPS, see docs/public.md)?" n; then PUBLIC=true; fi
  KEY="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
  umask 077
  cat > "$CONF/server.json" <<EOF
{
  "host": "0.0.0.0",
  "port": $PORT,
  "public": $PUBLIC,
  "trusted_proxies": ["127.0.0.1/32", "::1/128"],
  "key": "$KEY",
  "allow": ["127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
}
EOF
  umask 022
  ok "wrote $CONF/server.json (random admin key generated)"
fi

# ---------------------------------------------------------------- find ARK servers
say "Looking for ARK: Survival Ascended servers"
mapfile -t ROOTS < <(
  { find "$HOME" /opt /srv /home -maxdepth 6 -type d -path '*/ShooterGame/Saved/SavedArks' 2>/dev/null || true; } \
    | sed 's#/ShooterGame/Saved/SavedArks$##' | sort -u)
INSTANCES=()
add_instance() { # root
  local root="$1" map save name def
  save="$(ls -td "$root"/ShooterGame/Saved/SavedArks/*/ 2>/dev/null | head -1)"; save="${save%/}"
  [ -n "$save" ] || { warn "no world save yet in $root - start the server once first"; return; }
  map="$(basename "$save")"
  def="$(basename "$root" | sed -E 's/^(arkserver|asa-?server|ark)[-_]?//I')"; def="${def:-$map}"
  def="$(echo "$def" | tr -c 'A-Za-z0-9_.\n-' '_')"
  echo "  found ${c_b}$root${c_0} (map $map)"
  yesno "Track this server?" y || return 0
  ask "Short name for it (letters/numbers)" "$def"; name="$(echo "$REPLY" | tr -c 'A-Za-z0-9_.\n-' '_')"
  if [ ! -f "$CONF/agent-$name.json" ]; then
    umask 077
    cat > "$CONF/agent-$name.json" <<EOF
{
  "server_url": "http://127.0.0.1:$PORT",
  "key": "$KEY",
  "instance": "$name",
  "log_dir": "$root/ShooterGame/Saved/Logs",
  "save_dir": "$save",
  "interval": 15
}
EOF
    umask 022
    ok "wrote $CONF/agent-$name.json"
  else
    ok "keeping existing $CONF/agent-$name.json"
  fi
  INSTANCES+=("$name")
  install_plugin "$root"
}

# ---------------------------------------------------------------- LivePositions plugin (optional)
plugin_zip() { # newest release asset, else the prebuilt copy in this repo
  local origin api url tmp
  origin="$(git -C "$REPO_DIR" remote get-url origin 2>/dev/null || true)"; origin="${origin%.git}"
  if [[ "$origin" =~ ^https?://github\.com/([^/]+/[^/]+)$ ]]; then api="https://api.github.com/repos/${BASH_REMATCH[1]}/releases/latest"
  elif [[ "$origin" =~ ^(https?://[^/]+)/([^/]+/[^/]+)$ ]]; then api="${BASH_REMATCH[1]}/api/v1/repos/${BASH_REMATCH[2]}/releases/latest"; fi
  if [ -n "${api:-}" ] && command -v curl >/dev/null; then
    url="$(curl -fsSL "$api" 2>/dev/null | python3 -c 'import json,sys
for a in json.load(sys.stdin).get("assets",[]):
    if a["name"].startswith("LivePositions") and a["name"].endswith(".zip"): print(a["browser_download_url"]); break' 2>/dev/null || true)"
    if [ -n "$url" ]; then
      tmp="$(mktemp -d)"; curl -fsSL -o "$tmp/p.zip" "$url" && { echo "$tmp/p.zip"; return; }
    fi
  fi
  [ -f "$REPO_DIR/plugin/prebuilt/LivePositions.zip" ] && echo "$REPO_DIR/plugin/prebuilt/LivePositions.zip"
}
install_plugin() { # root
  local api="$1/ShooterGame/Binaries/Win64/ArkApi" dst zip
  if [ ! -d "$api" ]; then
    warn "AsaApi is not installed on this server - live map, events and player details need it."
    warn "See docs/plugin.md, then run ./install.sh again."
    return 0
  fi
  dst="$api/Plugins/LivePositions"
  yesno "Install/update the LivePositions plugin (needed for the live map)?" y || return 0
  zip="$(plugin_zip)"; [ -n "$zip" ] || { warn "no plugin download found - build it (plugin/README) or grab it from Releases"; return 0; }
  mkdir -p "$dst"
  python3 - "$zip" "$dst" <<'PY'
import os, sys, zipfile
zf, dst = zipfile.ZipFile(sys.argv[1]), sys.argv[2]
for n in zf.namelist():
    base = os.path.basename(n)
    if not base or (base == "config.json" and os.path.exists(os.path.join(dst, base))):
        continue  # keep the user's plugin config
    # write a temp file and rename it: a running ARK server keeps its (memory-mapped) old DLL intact
    target = os.path.join(dst, base)
    with zf.open(n) as src, open(target + ".new", "wb") as out:
        out.write(src.read())
    os.replace(target + ".new", target)
PY
  ok "plugin installed to $dst - restart the ARK server to load it"
}

if [ ${#ROOTS[@]} -eq 0 ]; then
  warn "No ARK server found automatically."
fi
for r in "${ROOTS[@]}"; do add_instance "$r"; done
if [ "$YES" = 0 ]; then
  while yesno "Add an ARK server in another folder?" n; do
    ask "Server folder (the one containing ShooterGame)" ""
    [ -d "$REPLY/ShooterGame" ] && add_instance "$REPLY" || warn "no ShooterGame folder in $REPLY"
  done
fi
for f in "$CONF"/agent-*.json; do  # agents set up earlier keep running
  [ -f "$f" ] || continue; n="$(basename "$f" .json)"; n="${n#agent-}"
  [[ " ${INSTANCES[*]-} " == *" $n "* ]] || INSTANCES+=("$n")
done

# ---------------------------------------------------------------- services
say "Installing background services"
PY="$(command -v python3)"
cat > "$UNITS/arkhimedes-server.service" <<EOF
[Unit]
Description=Arkhimedes web page
After=network-online.target

[Service]
Environment=PYTHONPATH=$DATA/app
Environment=PYTHONUNBUFFERED=1
ExecStart=$PY -m arkhimedes server $CONF/server.json
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
cat > "$UNITS/arkhimedes-agent@.service" <<EOF
[Unit]
Description=Arkhimedes agent for ARK server %i
After=arkhimedes-server.service

[Service]
Environment=PYTHONPATH=$DATA/app
Environment=PYTHONUNBUFFERED=1
ExecStart=$PY -m arkhimedes agent $CONF/agent-%i.json
Restart=on-failure
RestartSec=10
Nice=10

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable arkhimedes-server.service >/dev/null 2>&1
systemctl --user restart arkhimedes-server.service
ok "arkhimedes-server running"
for n in "${INSTANCES[@]-}"; do
  [ -n "$n" ] || continue
  systemctl --user enable "arkhimedes-agent@$n.service" >/dev/null 2>&1
  systemctl --user restart "arkhimedes-agent@$n.service"
  ok "arkhimedes-agent@$n running"
done
if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != "yes" ]; then
  warn "To keep Arkhimedes running when you log out, run once:  sudo loginctl enable-linger $USER"
fi

# ---------------------------------------------------------------- done
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
say "${c_g}Arkhimedes is running:${c_0} http://${IP:-localhost}:$PORT/"
if ! ls "$DATA/maps"/*.png >/dev/null 2>&1; then
  echo "  Tip: put a map picture in $DATA/maps/ to see it behind the live map (see docs/maps.md)."
fi
echo "  Admin key (for adding map pins): stored in $CONF/server.json"
echo "  Logs: journalctl --user -u arkhimedes-server -f"
