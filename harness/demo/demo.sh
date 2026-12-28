#!/usr/bin/env bash
# Runs the AEGIS demo on this computer (macOS or Linux). Nothing here touches staging, the live site or their databases.
#
#   bash harness/demo/demo.sh check     are all tools here, and are the ports free?
#   bash harness/demo/demo.sh setup     once, with internet: install and build
#   bash harness/demo/demo.sh key       optional: enter the Gemini key for the AI agent; it stays on this computer
#   bash harness/demo/demo.sh start     database, API, website and the agent of the test shop; the first time also a test company
#   bash harness/demo/demo.sh logins    the two test logins, owner and developer
#   bash harness/demo/demo.sh shop      the online shop, with its own Git repository and pipeline
#   bash harness/demo/demo.sh orders    normal orders and the alert rule until Ctrl+C; 25 minutes before the story
#   bash harness/demo/demo.sh release   THE STORY: a developer pushes a new version, and every UPI payment fails; "release 16:05" waits until that time
#   bash harness/demo/demo.sh compare   the newest incident: the truth, AEGIS, its AI agent and two simple guesses side by side
#   bash harness/demo/demo.sh history   the commits of the payment service in Git
#   bash harness/demo/demo.sh undo      takes the new version back by hand, without AEGIS
#   bash harness/demo/demo.sh fault     another fault, for a restart: 60% of the payments fail until the service is restarted; "fault 16:05" waits
#   bash harness/demo/demo.sh fault-end ends the fault without a restart
#   bash harness/demo/demo.sh restart   API, website and agent only; the shop, the orders and all data stay
#   bash harness/demo/demo.sh phone     the address for a phone on the same Wi-Fi
#   bash harness/demo/demo.sh stop      stops everything; accounts and incidents stay for the next start
set -u
cd "$(dirname "$0")/../.." || exit 1
LOGS="${TMPDIR:-/tmp}/aegis-demo"
PY=backend/.venv/bin/python
SHOP="docker compose -f lab/compose.yaml -f lab/compose.faults.yaml -f lab/compose.remediation.yaml -f lab/compose.release.yaml"
KEEP=lab/.env.remediation # made by lab/remediation_demo.py: the key, the settings of the agent and the two logins. Git ignores it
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

has_key() { [ -n "${GEMINI_API_KEY:-}" ] || grep -Eq '^GEMINI_API_KEY=.+' .env 2>/dev/null; }

at() { # a time like 16:05, and what happens then
  case "$1" in [0-2][0-9]:[0-5][0-9]) ;; *) die "Write the time like this: 16:05" ;; esac
  stay_awake
  echo "$2 at $1. Leave this window open."
  until [ "$(date +%H%M)" -ge "$(printf %s "$1" | tr -d :)" ]; do sleep 1; done
}

stay_awake() { if command -v caffeinate >/dev/null 2>&1; then caffeinate -i -w $$ & fi; } # a sleeping Mac sends no orders

load() { [ -f "$KEEP" ] || die "Run this first: bash harness/demo/demo.sh start"; set -a; . "./$KEEP"; set +a; }

start_api() {
  if ! running api; then
    busy 8000 && die "Port 8000 is used by another program. Close it first."
    host=127.0.0.1; [ "$(uname)" = Linux ] && host=0.0.0.0 # on Linux, containers cannot reach 127.0.0.1 of the computer
    # The orders of the shop fill about 3 MB a minute. With the normal limit of 100 MB per company, the storage is full after half an hour.
    AEGIS_TELEMETRY_MAX_MB="${AEGIS_TELEMETRY_MAX_MB:-1000}" AEGIS_TELEMETRY_TOTAL_MB="${AEGIS_TELEMETRY_TOTAL_MB:-2000}" AEGIS_TELEMETRY_MAX_RECORDS="${AEGIS_TELEMETRY_MAX_RECORDS:-1000000}" \
      AEGIS_REQUIRE_AUTH=1 nohup "$PY" -m uvicorn app.main:app --app-dir backend --host "$host" --port 8000 >"$LOGS/api.log" 2>&1 &
    echo $! >"$LOGS/api.pid"; disown # or the shell reports the planned restart as "Terminated"
  fi
  wait_for http://127.0.0.1:8000/api/health API "$LOGS/api.log"
}

stop_part() {
  if running "$1"; then kill "$(cat "$LOGS/$1.pid")" && echo "stopped  $1"; fi
  rm -f "$LOGS/$1.pid"
}

free() { n=0; while busy "$1"; do n=$((n + 1)); [ "$n" -gt 20 ] && die "Port $1 is still in use."; sleep 1; done; }

stop_aegis() {
  for part in agent web api; do
    stop_part "$part"
  done
}

running() { [ -f "$LOGS/$1.pid" ] && kill -0 "$(cat "$LOGS/$1.pid")" 2>/dev/null; }

case "${1:-help}" in
check)
  say "Tools"; check
  say "Ports"
  for p in 3000 8000 5433 8088 8098; do if busy "$p"; then echo "IN USE  port $p (fine if the demo is already running)"; else echo "OK    port $p is free"; fi; done
  say "Gemini"; if has_key; then echo "OK    a key is set"; else echo "NO KEY  everything works except the AI agent. To enter one: bash harness/demo/demo.sh key"; fi
  ;;
key)
  git check-ignore -q .env || die ".env is not ignored by Git here, so the key is not written."
  printf 'Paste the Gemini key and press Enter (it is not shown): '
  read -rs key; echo
  case "$key" in "" | *[!A-Za-z0-9._-]*) die "That does not look like a key. Nothing was changed." ;; esac
  umask 077; touch .env
  { grep -v '^GEMINI_API_KEY=' .env; printf 'GEMINI_API_KEY=%s\n' "$key"; } >.env.new; mv .env.new .env
  say "Saved in .env on this computer. Git ignores this file. Never send the key to anybody."
  echo "Next: bash harness/demo/demo.sh restart   (or start, if AEGIS is not running)"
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
  if [ -f "$KEEP" ]; then load; start_api; else
    start_api
    "$PY" lab/remediation_demo.py setup || die "The test company could not be made."
    load; stop_part api; free 8000; start_api # again, now with the settings of the agent
  fi
  if ! running agent; then
    busy 8098 && die "Port 8098 is used by another program. Close it first."
    nohup "$PY" lab/control.py >"$LOGS/agent.log" 2>&1 &
    echo $! >"$LOGS/agent.pid"; disown; sleep 1
    running agent || { tail -5 "$LOGS/agent.log"; die "The agent of the test shop did not start."; }
  fi
  echo "OK    agent of the test shop"
  if ! running web; then
    busy 3000 && die "Port 3000 is used by another program. Close it first."
    BACKEND_URL=http://localhost:8000 nohup node node_modules/next/dist/bin/next start -p 3000 >"$LOGS/web.log" 2>&1 &
    echo $! >"$LOGS/web.pid"; disown
  fi
  wait_for http://127.0.0.1:3000/ website "$LOGS/web.log"
  say "AEGIS runs: http://localhost:3000"
  echo "Two test logins, an owner and a developer: bash harness/demo/demo.sh logins"
  echo "Next: bash harness/demo/demo.sh shop"
  ;;
logins)
  load
  echo "Owner      $DEMO_OWNER"
  echo "Developer  $DEMO_DEVELOPER"
  echo "Password   $DEMO_PASSWORD   (both, only for this computer)"
  ;;
shop)
  answers http://127.0.0.1:8000/api/health || die "AEGIS is not running. First: bash harness/demo/demo.sh start"
  load
  say "Starting the test shop (the first time takes some minutes)"
  docker compose -f lab/compose.yaml build -q api-gateway || die "The program of the shop could not be built. The first time it needs an internet connection."
  "$PY" lab/pipeline.py start || die "The pipeline could not build the payment service."
  PAYMENT_IMAGE=$(cat lab/.shop/image) $SHOP up -d --wait || die "The test shop did not start."
  code=$(curl -s -o /dev/null -w '%{http_code}' --noproxy '*' --max-time 10 -X POST http://127.0.0.1:8088/orders -H 'content-type: application/json' -d '{"item":"book","card":"card:hdfc"}')
  [ "$code" = 200 ] || die "The shop answered $code to a test order instead of 200."
  say "The shop runs and took a test order. Open Telemetry in AEGIS: after some seconds it says Receiving."
  echo "Next, in a window of its own: bash harness/demo/demo.sh orders"
  ;;
orders)
  load; stay_awake
  python3.12 lab/alert.py &
  rule=$!; trap 'kill $rule 2>/dev/null' EXIT
  python3.12 harness/demo/orders.py
  ;;
release)
  load
  [ -n "${2:-}" ] && at "$2" "The developer pushes the new version"
  "$PY" lab/pipeline.py release || exit 1
  say "The pipeline is green, but every UPI payment fails now. In about 40 seconds the alert rule opens an incident in AEGIS (see the window with the orders). About a minute later AEGIS names the cause by itself."
  ;;
undo) load; "$PY" lab/pipeline.py undo ;;
history) "$PY" lab/pipeline.py log ;;
compare) load; "$PY" lab/compare.py ;;
fault)
  [ -n "${2:-}" ] && at "$2" "The fault starts"
  began=$(date '+%Y-%m-%d %H:%M:%S')
  "$PY" lab/remediation_demo.py fault || die "The fault could not start. Is the shop running?"
  echo "It began at $began. Use this time as 'Began' in the Workbench."
  echo "Report the incident 6 minutes later, so that the recovery check has enough to compare."
  ;;
fault-end) "$PY" lab/remediation_demo.py fault --clear ;;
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
  free 8000; free 3000; free 8098
  exec bash harness/demo/demo.sh start
  ;;
stop)
  stop_aegis
  AEGIS_CONNECTION_KEY=not-needed-here PAYMENT_IMAGE=not-needed-here $SHOP down -v
  docker compose stop db
  say "Stopped. Accounts and incidents are kept."
  ;;
*) sed -n '2,20p' "$0" | cut -c3- ;;
esac
