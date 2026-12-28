#!/usr/bin/env bash
# Runs the AEGIS demo on this computer (macOS or Linux). Nothing here touches staging, the live site or their databases.
#
#   bash harness/demo/demo.sh check     are all tools here, and are the ports free?
#   bash harness/demo/demo.sh setup     once, with internet: install and build
#   bash harness/demo/demo.sh start     database, API and website; then open http://localhost:3000
#   bash harness/demo/demo.sh shop      test shop; the first time it asks for the connection key of the Telemetry page
#   bash harness/demo/demo.sh orders    normal orders until Ctrl+C; 25 minutes before the fault
#   bash harness/demo/demo.sh fault     half of the payments fail for two minutes; "fault 16:05" waits until that time
#   bash harness/demo/demo.sh restart   API and website only; the shop, the orders and all data stay
#   bash harness/demo/demo.sh phone     the address for a phone on the same Wi-Fi
#   bash harness/demo/demo.sh stop      stops everything; accounts and incidents stay for the next start
set -u
cd "$(dirname "$0")/../.." || exit 1
LOGS="${TMPDIR:-/tmp}/aegis-demo"
PY=backend/.venv/bin/python
SHOP="docker compose -f lab/compose.yaml -f lab/compose.faults.yaml"
mkdir -p "$LOGS"

say() { printf '\n== %s\n' "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
answers() { curl -s -o /dev/null --noproxy '*' --max-time 3 "$1"; }

wait_for() { # address, name, log file
  n=0
  until answers "$1"; do
    n=$((n + 1))
    [ "$n" -gt 60 ] && { tail -15 "$3"; die "$2 did not start. The last lines of its log are above ($3)."; }
    sleep 1
  done
  echo "OK    $2"
}

check() {
  bad=0
  for tool in git node npm docker python3.12 curl; do
    if command -v "$tool" >/dev/null 2>&1; then echo "OK    $tool"; else echo "MISSING  $tool"; bad=1; fi
  done
  if command -v node >/dev/null 2>&1 && [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 20 ]; then echo "TOO OLD  node $(node -v), 20 or newer is needed"; bad=1; fi
  if command -v docker >/dev/null 2>&1; then
    if docker info >/dev/null 2>&1; then echo "OK    Docker is running"; else echo "NOT RUNNING  open Docker Desktop and wait until it says that it is running"; bad=1; fi
  fi
  [ "$bad" = 0 ] || die "Fix the lines above, then run this again. On a Mac: brew install python@3.12 node, brew install --cask docker-desktop, then open Docker Desktop."
}

stay_awake() { if command -v caffeinate >/dev/null 2>&1; then caffeinate -i -w $$ & fi; } # a sleeping Mac sends no orders

stop_aegis() {
  for part in web api; do
    if running "$part"; then kill "$(cat "$LOGS/$part.pid")" && echo "stopped  $part"; fi
    rm -f "$LOGS/$part.pid"
  done
}

running() { [ -f "$LOGS/$1.pid" ] && kill -0 "$(cat "$LOGS/$1.pid")" 2>/dev/null; }

case "${1:-help}" in
check)
  say "Tools"; check
  say "Ports"
  for p in 3000 8000 5433 8088; do if busy "$p"; then echo "IN USE  port $p (fine if the demo is already running)"; else echo "OK    port $p is free"; fi; done
  ;;
setup)
  check
  say "Python packages"
  [ -x "$PY" ] || python3.12 -m venv backend/.venv || die "The Python environment could not be made."
  "$PY" -m pip install -q -r backend/requirements.txt || die "pip failed. Is there an internet connection?"
  say "Website packages"
  npm install --no-fund --no-audit || die "npm install failed. Is there an internet connection?"
  say "Website build"
  BACKEND_URL=http://localhost:8000 npm run build || die "The build failed. It downloads fonts from Google, so it needs an internet connection."
  say "Images of the database"
  docker compose pull db || die "The database image could not be downloaded."
  say "READY. Next: bash harness/demo/demo.sh start"
  ;;
start)
  check
  [ -x "$PY" ] && [ -d .next ] || die "Run this first: bash harness/demo/demo.sh setup"
  say "Starting"
  docker compose up -d --wait db || die "The database did not start."
  echo "OK    database"
  if ! running api; then
    busy 8000 && die "Port 8000 is used by another program. Close it first."
    host=127.0.0.1; [ "$(uname)" = Linux ] && host=0.0.0.0 # on Linux, containers cannot reach 127.0.0.1 of the computer
    # The orders of the shop fill about 3 MB a minute. With the normal limit of 100 MB per company, the storage is full after half an hour.
    AEGIS_TELEMETRY_MAX_MB="${AEGIS_TELEMETRY_MAX_MB:-1000}" AEGIS_TELEMETRY_TOTAL_MB="${AEGIS_TELEMETRY_TOTAL_MB:-2000}" AEGIS_TELEMETRY_MAX_RECORDS="${AEGIS_TELEMETRY_MAX_RECORDS:-1000000}" \
      AEGIS_REQUIRE_AUTH=1 nohup "$PY" -m uvicorn app.main:app --app-dir backend --host "$host" --port 8000 >"$LOGS/api.log" 2>&1 &
    echo $! >"$LOGS/api.pid"
  fi
  wait_for http://127.0.0.1:8000/api/health API "$LOGS/api.log"
  if ! running web; then
    busy 3000 && die "Port 3000 is used by another program. Close it first."
    BACKEND_URL=http://localhost:8000 nohup node node_modules/next/dist/bin/next start -p 3000 >"$LOGS/web.log" 2>&1 &
    echo $! >"$LOGS/web.pid"
  fi
  wait_for http://127.0.0.1:3000/ website "$LOGS/web.log"
  say "AEGIS runs: http://localhost:3000"
  echo "First time: create an account and a company with an invented name. Then Telemetry, Connections, New connection:"
  echo "environment 'lab', kind of data 'Synthetic demonstration'. Copy the key. Next: bash harness/demo/demo.sh shop"
  ;;
shop)
  answers http://127.0.0.1:8000/api/health || die "AEGIS is not running. First: bash harness/demo/demo.sh start"
  if [ -z "${AEGIS_CONNECTION_KEY:-}" ] && [ -f .env.demo ]; then AEGIS_CONNECTION_KEY=$(sed -n 's/^AEGIS_CONNECTION_KEY=//p' .env.demo | tail -1); fi
  if [ -z "${AEGIS_CONNECTION_KEY:-}" ]; then
    printf 'Paste the connection key and press Enter (it is not shown): '; read -r -s AEGIS_CONNECTION_KEY; echo
    [ -n "$AEGIS_CONNECTION_KEY" ] || die "No key."
    (umask 077; printf 'AEGIS_CONNECTION_KEY=%s\n' "$AEGIS_CONNECTION_KEY" >>.env.demo)
    echo "Saved for the next start in .env.demo. Git ignores this file."
  fi
  export AEGIS_CONNECTION_KEY
  say "Starting the test shop (the first time takes some minutes)"
  $SHOP up -d --build --wait || die "The test shop did not start."
  code=$(curl -s -o /dev/null -w '%{http_code}' --noproxy '*' --max-time 10 -X POST http://127.0.0.1:8088/orders -H 'content-type: application/json' -d '{"item":"book","card":"ok"}')
  [ "$code" = 200 ] || die "The shop answered $code to a test order instead of 200."
  say "The shop runs and took a test order. Open Telemetry in AEGIS: after some seconds it says Receiving."
  echo "Next, in a window of its own: bash harness/demo/demo.sh orders"
  ;;
orders) stay_awake; python3.12 harness/demo/orders.py ;;
fault)
  if [ -n "${2:-}" ]; then
    case "$2" in [0-2][0-9]:[0-5][0-9]) ;; *) die "Write the time like this: fault 16:05" ;; esac
    stay_awake
    echo "The fault starts at $2. Leave this window open."
    until [ "$(date +%H%M)" -ge "$(printf %s "$2" | tr -d :)" ]; do sleep 1; done
  fi
  echo "Note the time: $(date '+%Y-%m-%d %H:%M:%S'). Use it as 'Began' in the Workbench."
  python3.12 lab/fault.py errors payment-service --share 0.5 --seconds 120 || die "The fault could not start. Is the shop running?"
  ;;
phone)
  answers http://127.0.0.1:3000/ || die "AEGIS is not running. First: bash harness/demo/demo.sh start"
  if [ "$(uname)" = Darwin ]; then ip=$(ipconfig getifaddr "$(route -n get default 2>/dev/null | awk '/interface:/ {print $2}')"); else ip=$(hostname -I | awk '{print $1}'); fi
  [ -n "$ip" ] || die "This computer has no network address. Is it connected to the Wi-Fi?"
  answers "http://$ip:3000/" || die "The website does not answer at http://$ip:3000."
  say "On a phone in the same Wi-Fi, open: http://$ip:3000"
  echo "Everybody in this Wi-Fi can open this page, so use your own Wi-Fi or a hotspot, and test data only."
  echo "If it does not load, the Wi-Fi keeps devices apart (many college networks do) or the firewall of this computer blocks it."
  ;;
restart)
  stop_aegis
  n=0; while busy 8000 || busy 3000; do n=$((n + 1)); [ "$n" -gt 20 ] && die "Port 8000 or 3000 is still in use."; sleep 1; done
  exec bash harness/demo/demo.sh start
  ;;
stop)
  stop_aegis
  AEGIS_CONNECTION_KEY=not-needed-here $SHOP down -v
  docker compose stop db
  say "Stopped. Accounts and incidents are kept."
  ;;
*) sed -n '2,12p' "$0" | cut -c3- ;;
esac
