#!/usr/bin/env bash
# Arkhimedes installer (Linux, systemd user services; no root needed).
#   ./install.sh               interactive install / update
#   ./install.sh --new-server  guided clean ARK + Arkhimedes LAN setup
#   ./install.sh --server-only set up the website on a separate host
#   ./install.sh --agent-only  set up the agent and optional plugin on the ARK host
#   ./install.sh --yes         accept every default (unattended)
#   ./install.sh --update-ark [FOLDER...]  update the ARK server itself (stop ARK first)
#   ./install.sh --uninstall   stop and remove the services (keeps your data and config)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/arkhimedes"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/arkhimedes"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
YES=0
MODE=both
if [ -t 1 ] && [ -z "${NO_COLOR-}" ]; then
  c_b=$'\e[1m'; c_g=$'\e[1;32m'; c_y=$'\e[33m'; c_r=$'\e[1;31m'; c_c=$'\e[1;36m'
  c_l=$'\e[1;34m'; c_u=$'\e[4;1;32m'; c_a=$'\e[1;33m'; c_0=$'\e[0m'
else
  c_b=""; c_g=""; c_y=""; c_r=""; c_c=""; c_l=""; c_u=""; c_a=""; c_0=""
fi
banner() {
  printf '%s' "$c_a"
  cat <<'EOF'
    ___         __   __    _                    __
   /   |  _____/ /__/ /_  (_)___ ___  ___  ____/ /__  _____
  / /| | / ___/ //_/ __ \/ / __ `__ \/ _ \/ __  / _ \/ ___/
 / ___ |/ /  / ,< / / / / / / / / / /  __/ /_/ /  __(__  )
/_/  |_/_/  /_/|_/_/ /_/_/_/ /_/ /_/\___/\__,_/\___/____/
EOF
  printf '%s\n  %s%s\n\n' "$c_0" "${c_c}$1" "$c_0"
}
setting() { echo "  $1  ${c_l}$2:${c_0} ${c_u}$3${c_0}"; }   # setting emoji label value
say()  { echo; echo "  🔹  ${c_c}$*${c_0}"; }
ok()   { echo "  ✔️   ${c_g}$*${c_0}"; }
warn() { echo "  ⚠️   ${c_y}$*${c_0}"; }
die()  { echo "  ✖️   ${c_r}$*${c_0}" >&2; exit 1; }
ask() { # ask "question" default -> REPLY
  if [ "$YES" = 1 ]; then REPLY="$2"; return; fi
  read -r -p "  ❓  $1 [${2}]: " REPLY </dev/tty || true; REPLY="${REPLY:-$2}"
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

if [ "${1-}" = --update-ark ]; then
  shift
  cd "$REPO_DIR"
  exec python3 -m arkhimedes.update_ark "$@"
fi
for a in "$@"; do
  case "$a" in
    -y|--yes) YES=1 ;;
    --uninstall) uninstall ;;
    --server-only|--agent-only)
      [ "$MODE" = both ] || die "choose only one of --server-only and --agent-only"
      MODE="${a#--}" ;;
    --new-server)
      [ "$#" = 1 ] || die "--new-server must be used on its own"
      cd "$REPO_DIR"
      exec python3 -m arkhimedes.setup_ark ;;
    -h|--help) sed -n 2,9p "$0"; exit 0 ;;
    *) die "unknown option $a" ;;
  esac
done

case "$MODE" in
  server-only) WHAT="Website only (ARK runs on another machine)" ;;
  agent-only)  WHAT="ARK agent only (website runs on another machine)" ;;
  *)           WHAT="Website + agent for existing ARK servers on this machine" ;;
esac
banner "Live map, stats site and TV newsroom for ARK: Survival Ascended"
setting "🦖" "Install type" "$WHAT"
setting "🏷️ " "Version" "$(git -C "$REPO_DIR" describe --tags --always 2>/dev/null || echo 'from folder')"
setting "🐧" "Operating system" "$(. /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-Linux}" || uname -s)"
setting "👤" "Runs as" "$USER (systemd user services, no root)"
setting "📁" "Program files" "$DATA/app"
setting "🗂️ " "Config files" "$CONF"
if [ "$YES" = 1 ]; then setting "⚡" "Answers" "defaults (--yes)"; fi
echo
echo "  🚀  ${c_g}Installing Arkhimedes using the above settings${c_0}"
echo

# ---------------------------------------------------------------- requirements
say "Checking requirements"
command -v python3 >/dev/null || die "python3 is required (sudo apt install python3)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die "Python 3.9 or newer is required"
python3 -c 'import sqlite3' || die "Python's sqlite3 module is missing (sudo apt install libsqlite3-0)"
command -v systemctl >/dev/null || die "systemd is required for the background services"
ok "Python $(python3 -c 'import platform;print(platform.python_version())') and systemd found"

# ---------------------------------------------------------------- migrate an old "arkstats" install
OLD_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/arkstats"
OLD_DATA="${XDG_DATA_HOME:-$HOME/.local/share}/arkstats"
if [ "$MODE" = both ] && [ -d "$OLD_CONF" ] && [ ! -e "$CONF/server.json" ]; then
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
if [ "$MODE" = agent-only ]; then
  SERVER_URL=""
elif [ -f "$CONF/server.json" ]; then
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
if [ "$MODE" = both ]; then
  SERVER_URL="http://127.0.0.1:$PORT"
fi

# ---------------------------------------------------------------- find ARK servers
INSTANCES=()
remote_connection() {
  ask "Arkhimedes website URL (e.g. https://stats.example.com)" ""
  SERVER_URL="$REPLY"
  python3 -c '
import sys
from urllib.parse import urlsplit

try:
    url = urlsplit(sys.argv[1])
    valid = (url.scheme in ("http", "https") and url.hostname and
             not (url.username is not None or url.query or url.fragment) and
             (url.port is None or url.port > 0) and not any(c.isspace() for c in sys.argv[1]))
except ValueError:
    valid = False
sys.exit(0 if valid else 1)
' "$SERVER_URL" || die "enter a valid http:// or https:// website URL without credentials, query or fragment"
  echo "  On the website host, open ~/.config/arkhimedes/server.json and copy the value next to \"key\"."
  read -r -s -p "  Paste the website's agent password (shared key, input hidden): " KEY </dev/tty || die "could not read the shared key"
  echo
  [ -n "$KEY" ] || die "the shared key cannot be empty"
}

add_instance() { # root
  local root="$1" map save="" dir name def
  for dir in "$root"/ShooterGame/Saved/SavedArks/*/; do
    [ -d "$dir" ] || continue
    if [ -z "$save" ] || [ "$dir" -nt "$save" ]; then save="${dir%/}"; fi
  done
  [ -n "$save" ] || { warn "no world save yet in $root - start the server once first"; return; }
  map="$(basename "$save")"
  def="$(basename "$root" | sed -E 's/^(arkserver|asa-?server|ark)[-_]?//I')"; def="${def:-$map}"
  def="$(echo "$def" | tr -c 'A-Za-z0-9_.\n-' '_')"
  echo "  found ${c_b}$root${c_0} (map $map)"
  yesno "Track this server?" y || return 0
  ask "Short name for it (letters/numbers)" "$def"; name="$(echo "$REPLY" | tr -c 'A-Za-z0-9_.\n-' '_')"
  if [ ! -f "$CONF/agent-$name.json" ]; then
    [ -n "$SERVER_URL" ] || remote_connection
    umask 077
    printf '%s' "$KEY" | python3 -c '
import json, sys

path, url, instance, log_dir, save_dir = sys.argv[1:]
with open(path, "x", encoding="utf-8") as config:
    json.dump(dict(server_url=url, key=sys.stdin.read(), instance=instance,
                   log_dir=log_dir, save_dir=save_dir, interval=15), config, indent=2)
    config.write("\n")
' "$CONF/agent-$name.json" "$SERVER_URL" "$name" "$root/ShooterGame/Saved/Logs" "$save"
    umask 022
    ok "wrote $CONF/agent-$name.json"
  else
    ok "keeping existing $CONF/agent-$name.json"
  fi
  INSTANCES+=("$name")
  install_plugin "$root"
}

# ---------------------------------------------------------------- AsaApi and LivePositions (optional)
install_plugin() { # root
  local win64="$1/ShooterGame/Binaries/Win64"
  local args=()
  if [ ! -f "$win64/AsaApiLoader.exe" ] && [ ! -f "$win64/ArkApi/AsaApi.dll" ]; then
    warn "AsaApi is optional and must match your ARK server build. See docs/plugin.md."
    yesno "With ARK stopped, download and install AsaApi and LivePositions?" n || return 0
    args+=(--with-asaapi)
  else
    yesno "With ARK stopped, install/update the LivePositions plugin?" y || return 0
  fi
  if ! python3 "$REPO_DIR/arkhimedes/install_plugin.py" "$1" "${args[@]}"; then
    warn "Plugin setup did not complete for $1. Continuing with log and save tracking; see docs/plugin.md."
  fi
}

if [ "$MODE" != server-only ]; then
  if [ "$MODE" != agent-only ] || [ "$YES" = 0 ]; then
    say "Looking for ARK: Survival Ascended servers"
    mapfile -t ROOTS < <(
      { find "$HOME" /opt /srv /home -maxdepth 6 -type d -path '*/ShooterGame/Saved/SavedArks' 2>/dev/null || true; } \
        | sed 's#/ShooterGame/Saved/SavedArks$##' | sort -u)
    [ ${#ROOTS[@]} -ne 0 ] || warn "No ARK server found automatically."
    for r in "${ROOTS[@]}"; do add_instance "$r"; done
    if [ "$YES" = 0 ]; then
      while yesno "Add an ARK server in another folder?" n; do
        ask "Server folder (the one containing ShooterGame)" ""
        [ -d "$REPLY/ShooterGame" ] && add_instance "$REPLY" || warn "no ShooterGame folder in $REPLY"
      done
    fi
  fi
  for f in "$CONF"/agent-*.json; do  # agents set up earlier keep running
    [ -f "$f" ] || continue; n="$(basename "$f" .json)"; n="${n#agent-}"
    [[ " ${INSTANCES[*]-} " == *" $n "* ]] || INSTANCES+=("$n")
  done
  if [ "$MODE" = agent-only ] && [ ${#INSTANCES[@]} -eq 0 ]; then
    die "no agents configured. Run ./install.sh --agent-only interactively with a saved ARK world."
  fi
fi

# ---------------------------------------------------------------- services
say "Installing background services"
PY="$(command -v python3)"
if [ "$MODE" != agent-only ]; then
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
fi
if [ "$MODE" != server-only ]; then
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
fi
systemctl --user daemon-reload
if [ "$MODE" != agent-only ]; then
  systemctl --user enable arkhimedes-server.service >/dev/null 2>&1
  systemctl --user restart arkhimedes-server.service
  ok "arkhimedes-server running"
fi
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
if [ "$MODE" = agent-only ]; then
  say "Arkhimedes agents are running. Open the dashboard on the website host."
  echo "  Logs: journalctl --user -u 'arkhimedes-agent@*' -f"
  exit 0
fi
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "  🎉  ${c_g}Arkhimedes is running${c_0}"
setting "🌐" "Stats page" "http://${IP:-localhost}:$PORT/"
if ! ls "$DATA/maps"/*.png >/dev/null 2>&1; then
  echo "  💡  Tip: put a map picture in $DATA/maps/ to see it behind the live map (see docs/maps.md)."
fi
setting "🔑" "Shared key (agents, map pins, kiosk)" "$CONF/server.json"
setting "📜" "Logs" "journalctl --user -u arkhimedes-server -f"
