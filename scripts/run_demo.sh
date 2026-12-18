#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"

resolve_path() {
  local base="$1" value="$2"
  case "$value" in
    /*) printf '%s\n' "$value" ;;
    *) printf '%s/%s\n' "$base" "$value" ;;
  esac
}

BACKEND_WORKTREE="$(resolve_path "$REPO_ROOT" "${DEMO_BACKEND_WORKTREE:-$REPO_ROOT}")"
RUNTIME_DIR="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_RUNTIME_DIR:-.demo}")"
TEMPLATE_DB="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_TEMPLATE_DB:-data/demo_template.db}")"
TEMPLATE_SHA256_FILE="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_TEMPLATE_SHA256_FILE:-data/demo_template.db.sha256}")"
DEMO_DB="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_DB:-$RUNTIME_DIR/live-demo.db}")"

DEMO_PYTHON="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_PYTHON:-.venv/bin/python}")"
DEMO_MQTT_HOST="${DEMO_MQTT_HOST:-127.0.0.1}"
DEMO_MQTT_PORT="${DEMO_MQTT_PORT:-1888}"
DEMO_MQTT_CONTAINER="${DEMO_MQTT_CONTAINER:-smartegrid-demo-mqtt}"
DEMO_MQTT_CONFIG="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_MQTT_CONFIG:-mosquitto/mosquitto.conf}")"
DEMO_MQTT_DATA_DIR="$(resolve_path "$BACKEND_WORKTREE" "${DEMO_MQTT_DATA_DIR:-$RUNTIME_DIR/mqtt-data}")"
DEMO_BACKEND_HOST="${DEMO_BACKEND_HOST:-127.0.0.1}"
DEMO_BACKEND_PORT="${DEMO_BACKEND_PORT:-18006}"
DEMO_FRONTEND_HOST="${DEMO_FRONTEND_HOST:-127.0.0.1}"
DEMO_FRONTEND_PORT="${DEMO_FRONTEND_PORT:-5176}"
DEMO_FRONTEND_URL="${DEMO_FRONTEND_URL:-http://$DEMO_FRONTEND_HOST:$DEMO_FRONTEND_PORT}"
DEMO_FRONTEND_ROOT="${DEMO_FRONTEND_ROOT:-}"
DEMO_CORS_ORIGINS="${DEMO_CORS_ORIGINS:-http://$DEMO_FRONTEND_HOST:$DEMO_FRONTEND_PORT,http://localhost:$DEMO_FRONTEND_PORT}"
DEMO_PUBLISH_INTERVAL="${DEMO_PUBLISH_INTERVAL:-5}"
DEMO_REPLAY_START="${DEMO_REPLAY_START:-2026-01-07T00:00:00}"
DEMO_REPLAY_END="${DEMO_REPLAY_END:-2026-01-08T00:00:00}"
DEMO_START_REPLAY="${DEMO_START_REPLAY:-1}"
DEMO_READY_TIMEOUT="${DEMO_READY_TIMEOUT:-30}"
DEMO_HISTORY_HORIZON_HOURS="${DEMO_HISTORY_HORIZON_HOURS:-24}"
DEMO_AI_ANALYSIS_HORIZON_HOURS="${DEMO_AI_ANALYSIS_HORIZON_HOURS:-168}"

BACKEND_PID_FILE="$RUNTIME_DIR/demo-backend.pid"
SIMULATOR_PID_FILE="$RUNTIME_DIR/demo-simulator.pid"
FRONTEND_PID_FILE="$RUNTIME_DIR/demo-frontend.pid"
BACKEND_LOG="$RUNTIME_DIR/demo-backend.log"
SIMULATOR_LOG="$RUNTIME_DIR/demo-simulator.log"
FRONTEND_LOG="$RUNTIME_DIR/demo-frontend.log"
HEALTH_URL="http://$DEMO_BACKEND_HOST:$DEMO_BACKEND_PORT/health"
FRONTEND_ROOT_FILE="$RUNTIME_DIR/demo-frontend-root"

die() {
  echo "[demo] ERROR: $*" >&2
  exit 1
}

log() {
  echo "[demo] $*"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 \
    || die "required command not found: $1"
}

validate_scope() {
  [[ -d "$BACKEND_WORKTREE" ]] || die "backend repository not found: $BACKEND_WORKTREE"
  mkdir -p "$RUNTIME_DIR"

  case "$DEMO_DB" in
    "$RUNTIME_DIR"/*) ;;
    *) die "DEMO_DB must remain inside DEMO_RUNTIME_DIR: $DEMO_DB" ;;
  esac

  [[ "$DEMO_DB" != "$TEMPLATE_DB" ]] \
    || die "DEMO_DB cannot be the immutable template"
  [[ "$TEMPLATE_DB" != "$RUNTIME_DIR"/* ]] \
    || die "the immutable template must not be stored in DEMO_RUNTIME_DIR"
  [[ -n "$DEMO_MQTT_CONTAINER" ]] \
    || die "DEMO_MQTT_CONTAINER cannot be empty"
}

resolve_python() {
  if [[ ! -x "$DEMO_PYTHON" ]]; then
    die "Python interpreter not found at $DEMO_PYTHON. From the backend repository root, run: uv venv --python 3.14.8 .venv && uv pip install --python .venv/bin/python -r requirements-dev.txt"
  fi
}

sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    die "shasum or sha256sum is required to verify the immutable template"
  fi
}

verify_template_hash() {
  [[ -f "$TEMPLATE_DB" ]] || die "immutable template not found: $TEMPLATE_DB. Recreate it with: $DEMO_PYTHON scripts/create_demo_template.py"
  [[ -f "$TEMPLATE_SHA256_FILE" ]] || die "template checksum not found: $TEMPLATE_SHA256_FILE. Recreate it with: $DEMO_PYTHON scripts/create_demo_template.py"

  local expected actual
  expected="$(awk 'NF { print $1; exit }' "$TEMPLATE_SHA256_FILE")"
  actual="$(sha256 "$TEMPLATE_DB")"
  [[ "$expected" == "$actual" ]] || die "immutable template checksum mismatch; do not overwrite it in place"

  chmod a-w "$TEMPLATE_DB" 2>/dev/null || true
}

verify_database() {
  local database="$1"

  "$DEMO_PYTHON" - "$database" <<'PY'
import sqlite3
import sys

path = sys.argv[1]
connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
try:
    integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
    readings = connection.execute("SELECT COUNT(*) FROM telemetry_readings").fetchone()[0]
    meters = connection.execute("SELECT COUNT(*) FROM meters").fetchone()[0]
    per_meter = connection.execute(
        "SELECT meter_id, COUNT(*) FROM telemetry_readings GROUP BY meter_id ORDER BY meter_id"
    ).fetchall()
    invalid = connection.execute(
        """
        SELECT COUNT(*)
        FROM telemetry_readings
        WHERE schema_version != '1.0'
           OR meter_id IS NULL
           OR building_id IS NULL
           OR timestamp IS NULL
           OR published_at IS NULL
           OR interval_seconds != 900
           OR voltage_v IS NULL
           OR current_a IS NULL
           OR power_factor IS NULL
           OR power_w IS NULL
           OR energy_kwh IS NULL
           OR occupancy IS NULL
           OR temperature_c IS NULL
           OR solar_generation_kwh IS NULL
           OR battery_charge_kwh IS NULL
           OR battery_discharge_kwh IS NULL
           OR battery_soc_kwh IS NULL
           OR grid_import_kwh IS NULL
           OR grid_export_kwh IS NULL
        """
    ).fetchone()[0]
    outside_window = connection.execute(
        """
        SELECT COUNT(*)
        FROM telemetry_readings
        WHERE timestamp < '2026-01-01 00:00:00'
           OR timestamp >= '2026-01-07 00:00:00'
        """
    ).fetchone()[0]
finally:
    connection.close()

expected_meters = [f"M{index:03d}" for index in range(1, 11)]
actual_meters = [meter_id for meter_id, _ in per_meter]
if integrity != "ok":
    raise SystemExit(f"database integrity check failed: {integrity}")
if foreign_keys:
    raise SystemExit(f"database foreign-key check failed: {foreign_keys}")
if readings != 5760 or meters != 10:
    raise SystemExit(f"expected 5760 readings and 10 meters, got {readings} and {meters}")
if actual_meters != expected_meters or any(count != 576 for _, count in per_meter):
    raise SystemExit(f"unexpected per-meter template counts: {per_meter}")
if invalid or outside_window:
    raise SystemExit(f"template contains invalid rows ({invalid}) or out-of-window rows ({outside_window})")

print(f"validated database: {path} ({readings} readings, {meters} meters)")
PY
}

listener_pids() {
  lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true
}

process_cwd() {
  lsof -a -p "$1" -d cwd -Fn 2>/dev/null \
    | sed -n 's/^n//p' \
    | head -n 1
}

backend_process_is_expected() {
  local pid="$1" command cwd
  command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  cwd="$(process_cwd "$pid")"
  [[ "$command" == *"app.main:app"* ]] \
    && [[ "$command" == *"--port $DEMO_BACKEND_PORT"* ]] \
    && [[ "$cwd" == "$BACKEND_WORKTREE" ]]
}

simulator_process_is_expected() {
  local pid="$1" command cwd
  command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  cwd="$(process_cwd "$pid")"
  [[ "$command" == *"simulator.main"* ]] \
    && [[ "$cwd" == "$BACKEND_WORKTREE" ]]
}

frontend_process_is_expected() {
  local pid="$1" command cwd
  command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  cwd="$(process_cwd "$pid")"
  [[ "$command" == *"vite"* ]] \
    && [[ "$command" == *"--port $DEMO_FRONTEND_PORT"* ]] \
    && [[ "$cwd" == "$(cat "$FRONTEND_ROOT_FILE" 2>/dev/null || true)" ]]
}

stop_pid() {
  local pid="$1" description="$2"

  if ! kill -0 "$pid" 2>/dev/null; then
    return 0
  fi

  log "stopping $description (pid $pid)"
  kill -TERM "$pid"
  for _ in {1..100}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
    sleep 0.1
  done

  die "$description (pid $pid) did not stop cleanly; refusing to replace the database"
}

stop_simulator() {
  [[ -f "$SIMULATOR_PID_FILE" ]] || return 0

  local pid
  pid="$(<"$SIMULATOR_PID_FILE")"
  if kill -0 "$pid" 2>/dev/null; then
    simulator_process_is_expected "$pid" \
      || die "refusing to stop unrecognized simulator process $pid"
    stop_pid "$pid" "demo simulator"
  fi
  rm -f "$SIMULATOR_PID_FILE"
}

stop_backend() {
  local pids pid stopped
  pids=""
  stopped=""
  if [[ -f "$BACKEND_PID_FILE" ]]; then
    pids="$(<"$BACKEND_PID_FILE")"
  fi
  pids="$pids $(listener_pids "$DEMO_BACKEND_PORT")"

  for pid in $pids; do
    case " $stopped " in
      *" $pid "*) continue ;;
    esac
    stopped="$stopped $pid"
    if ! kill -0 "$pid" 2>/dev/null; then
      continue
    fi
    backend_process_is_expected "$pid" \
      || die "refusing to stop unrecognized process $pid on demo backend port $DEMO_BACKEND_PORT"
    stop_pid "$pid" "demo backend"
  done
  [[ -z "$(listener_pids "$DEMO_BACKEND_PORT")" ]] \
    || die "demo backend port $DEMO_BACKEND_PORT is still occupied; refusing to replace the database"
  rm -f "$BACKEND_PID_FILE"
}

stop_frontend() {
  [[ -f "$FRONTEND_PID_FILE" ]] || return 0

  local pid
  pid="$(<"$FRONTEND_PID_FILE")"
  if kill -0 "$pid" 2>/dev/null; then
    frontend_process_is_expected "$pid" \
      || die "refusing to stop unrecognized process $pid"
    stop_pid "$pid" "demo frontend"
  fi
  rm -f "$FRONTEND_PID_FILE" "$FRONTEND_ROOT_FILE"
}

restore_database() {
  mkdir -p "$RUNTIME_DIR"
  local temporary
  temporary="$(mktemp "$RUNTIME_DIR/.demo-database.XXXXXX")"
  if ! cp "$TEMPLATE_DB" "$temporary"; then
    rm -f "$temporary"
    die "could not copy the immutable template"
  fi
  chmod 600 "$temporary"
  mv -f "$temporary" "$DEMO_DB"
  log "restored fresh demo database: $DEMO_DB"
}

start_detached() {
  local cwd="$1" log_file="$2" pid_file="$3"
  shift 3
  (
    cd "$cwd"
    exec "$DEMO_PYTHON" -c '
import os
import sys

try:
    os.setsid()
except PermissionError:
    pass
os.execvpe(sys.argv[1], sys.argv[1:], os.environ)
' "$@"
  ) >> "$log_file" 2>&1 < /dev/null &
  echo "$!" > "$pid_file"
}

start_backend() {
  : > "$BACKEND_LOG"
  export DATABASE_URL="sqlite+aiosqlite:////${DEMO_DB#/}"
  export MQTT_HOST="$DEMO_MQTT_HOST"
  export MQTT_PORT="$DEMO_MQTT_PORT"
  export CORS_ORIGINS="$DEMO_CORS_ORIGINS"
  export PYTHONUNBUFFERED=1
  start_detached "$BACKEND_WORKTREE" "$BACKEND_LOG" "$BACKEND_PID_FILE" \
    "$DEMO_PYTHON" -m uvicorn app.main:app \
    --host "$DEMO_BACKEND_HOST" \
    --port "$DEMO_BACKEND_PORT" \
    --workers 1
  log "started demo backend (pid $(<"$BACKEND_PID_FILE"))"
}

mqtt_ready() {
  "$DEMO_PYTHON" - "$DEMO_MQTT_HOST" "$DEMO_MQTT_PORT" <<'PY'
import socket
import sys

host, port = sys.argv[1], int(sys.argv[2])
with socket.create_connection((host, port), timeout=1):
    pass
PY
}

ensure_mqtt() {
  if mqtt_ready; then
    log "reusing MQTT broker at $DEMO_MQTT_HOST:$DEMO_MQTT_PORT"
    return 0
  fi

  require_command docker
  [[ -f "$DEMO_MQTT_CONFIG" ]] \
    || die "Mosquitto configuration not found at $DEMO_MQTT_CONFIG"
  mkdir -p "$DEMO_MQTT_DATA_DIR"

  if docker inspect "$DEMO_MQTT_CONTAINER" >/dev/null 2>&1; then
    local running
    running="$(docker inspect -f '{{.State.Running}}' "$DEMO_MQTT_CONTAINER")"
    if [[ "$running" != "true" ]]; then
      log "starting dedicated MQTT container $DEMO_MQTT_CONTAINER"
      docker start "$DEMO_MQTT_CONTAINER" >/dev/null
    else
      log "reusing dedicated MQTT container $DEMO_MQTT_CONTAINER"
    fi
  else
    log "starting dedicated MQTT container $DEMO_MQTT_CONTAINER"
    docker run -d \
      --name "$DEMO_MQTT_CONTAINER" \
      --restart unless-stopped \
      -p "127.0.0.1:$DEMO_MQTT_PORT:1883" \
      -v "$DEMO_MQTT_CONFIG:/mosquitto/config/mosquitto.conf:ro" \
      -v "$DEMO_MQTT_DATA_DIR:/mosquitto/data" \
      eclipse-mosquitto:2 >/dev/null
  fi
}

backend_ready() {
  curl -fsS --max-time 2 "$HEALTH_URL" >/dev/null
  grep -q "MQTT connected" "$BACKEND_LOG"
}

frontend_ready() {
  curl -fsS --max-time 2 "$DEMO_FRONTEND_URL/" >/dev/null
}

discover_frontend() {
  if [[ -n "$DEMO_FRONTEND_ROOT" ]]; then
    DEMO_FRONTEND_ROOT="$(resolve_path "$BACKEND_WORKTREE" "$DEMO_FRONTEND_ROOT")"
    [[ -f "$DEMO_FRONTEND_ROOT/package.json" ]] \
      || die "configured frontend repository does not contain package.json: $DEMO_FRONTEND_ROOT"
    return 0
  fi

  local candidate
  for candidate in \
    "$BACKEND_WORKTREE/../smartegrid-dashboard/smartegrid-dashboard" \
    "$BACKEND_WORKTREE/../smartegrid-dashboard"; do
    if [[ -f "$candidate/package.json" ]]; then
      DEMO_FRONTEND_ROOT="$(cd "$candidate" && pwd -P)"
      return 0
    fi
  done

  die "frontend is not reachable at $DEMO_FRONTEND_URL and no sibling dashboard was found; clone it beside the backend or set DEMO_FRONTEND_ROOT=/path/to/smartegrid-dashboard"
}

start_frontend() {
  if frontend_ready; then
    if [[ -f "$FRONTEND_PID_FILE" ]]; then
      local managed_pid
      managed_pid="$(<"$FRONTEND_PID_FILE")"
      if ! kill -0 "$managed_pid" 2>/dev/null || ! frontend_process_is_expected "$managed_pid"; then
        rm -f "$FRONTEND_PID_FILE" "$FRONTEND_ROOT_FILE"
      fi
    fi
    log "reusing frontend at $DEMO_FRONTEND_URL"
    return 0
  fi

  discover_frontend
  local vite="$DEMO_FRONTEND_ROOT/node_modules/.bin/vite"
  [[ -x "$vite" ]] \
    || die "frontend dependencies are missing at $DEMO_FRONTEND_ROOT. Run npm install (or npm ci) there, then rerun the demo launcher"

  : > "$FRONTEND_LOG"
  export VITE_DATA_SOURCE=backend
  export VITE_API_BASE_URL="http://$DEMO_BACKEND_HOST:$DEMO_BACKEND_PORT/api/v1"
  export VITE_WS_URL="ws://$DEMO_BACKEND_HOST:$DEMO_BACKEND_PORT/ws/live"
  export VITE_HISTORY_HORIZON_HOURS="$DEMO_HISTORY_HORIZON_HOURS"
  export VITE_AI_ANALYSIS_HORIZON_HOURS="$DEMO_AI_ANALYSIS_HORIZON_HOURS"
  printf '%s\n' "$DEMO_FRONTEND_ROOT" > "$FRONTEND_ROOT_FILE"
  start_detached "$DEMO_FRONTEND_ROOT" "$FRONTEND_LOG" "$FRONTEND_PID_FILE" \
    "$vite" --host "$DEMO_FRONTEND_HOST" --port "$DEMO_FRONTEND_PORT"
  log "started demo frontend (pid $(<"$FRONTEND_PID_FILE"))"
}

wait_for_readiness() {
  local deadline=$((SECONDS + DEMO_READY_TIMEOUT))
  while (( SECONDS < deadline )); do
    if mqtt_ready && backend_ready && frontend_ready; then
      log "MQTT, backend, and frontend are ready"
      return 0
    fi
    sleep 1
  done
  tail -n 40 "$BACKEND_LOG" >&2 || true
  tail -n 40 "$FRONTEND_LOG" >&2 || true
  die "demo readiness check timed out"
}

start_simulator() {
  if [[ "$DEMO_START_REPLAY" != "1" ]]; then
    log "replay not started (DEMO_START_REPLAY=$DEMO_START_REPLAY)"
    return 0
  fi

  : > "$SIMULATOR_LOG"
  export REPLAY_START="$DEMO_REPLAY_START"
  export REPLAY_END="$DEMO_REPLAY_END"
  export PUBLISH_INTERVAL="$DEMO_PUBLISH_INTERVAL"
  export MQTT_HOST="$DEMO_MQTT_HOST"
  export MQTT_PORT="$DEMO_MQTT_PORT"
  export PYTHONUNBUFFERED=1
  start_detached "$BACKEND_WORKTREE" "$SIMULATOR_LOG" "$SIMULATOR_PID_FILE" \
    "$DEMO_PYTHON" -m simulator.main
  log "started day-seven replay (pid $(<"$SIMULATOR_PID_FILE"), interval ${DEMO_PUBLISH_INTERVAL}s)"
}

start_demo() {
  validate_scope
  resolve_python
  require_command curl
  require_command lsof
  verify_template_hash
  verify_database "$TEMPLATE_DB"

  ensure_mqtt
  stop_simulator
  stop_backend
  restore_database
  verify_database "$DEMO_DB"
  start_backend
  start_frontend
  wait_for_readiness
  start_simulator
}

status_demo() {
  validate_scope
  resolve_python
  verify_template_hash
  if [[ -f "$DEMO_DB" ]]; then
    "$DEMO_PYTHON" - "$DEMO_DB" <<'PY'
import sqlite3
import sys

path = sys.argv[1]
connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
try:
    integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    readings = connection.execute("SELECT COUNT(*) FROM telemetry_readings").fetchone()[0]
    meters = connection.execute("SELECT COUNT(DISTINCT meter_id) FROM telemetry_readings").fetchone()[0]
    first = connection.execute("SELECT MIN(timestamp) FROM telemetry_readings").fetchone()[0]
    last = connection.execute("SELECT MAX(timestamp) FROM telemetry_readings").fetchone()[0]
finally:
    connection.close()
if integrity != "ok":
    raise SystemExit(f"database integrity check failed: {integrity}")
print(f"working database: {path} ({readings} readings, {meters} meters, {first}..{last})")
PY
  else
    log "working database not found: $DEMO_DB"
  fi
  log "repository: $BACKEND_WORKTREE"
  log "dashboard: $DEMO_FRONTEND_URL"
  log "backend: $HEALTH_URL"
  log "MQTT: $DEMO_MQTT_HOST:$DEMO_MQTT_PORT"
  [[ -n "$DEMO_FRONTEND_ROOT" ]] && log "frontend root: $DEMO_FRONTEND_ROOT" || true
  [[ -f "$BACKEND_PID_FILE" ]] && log "backend pid: $(<"$BACKEND_PID_FILE")" || true
  [[ -f "$SIMULATOR_PID_FILE" ]] && log "simulator pid: $(<"$SIMULATOR_PID_FILE")" || true
  [[ -f "$FRONTEND_PID_FILE" ]] && log "frontend pid: $(<"$FRONTEND_PID_FILE")" || log "frontend pid: reused or not managed"
  if mqtt_ready; then log "MQTT status: ready"; else log "MQTT status: unavailable"; fi
  if curl -fsS --max-time 2 "$HEALTH_URL" >/dev/null; then log "backend status: ready"; else log "backend status: unavailable"; fi
  if frontend_ready; then log "frontend status: ready"; else log "frontend status: unavailable"; fi
}

usage() {
  cat <<EOF
Usage: $(basename "$0") {start|reset|restart|stop|status}

The launcher resolves all default paths from the backend repository. It restores
the isolated .demo/live-demo.db from the immutable six-day template, starts or
reuses the configured MQTT broker and dashboard, restarts the one-worker API,
and optionally starts the day-seven replay. Use DEMO_START_REPLAY=0 to prepare
the database without beginning replay.

Defaults:
  runtime:  .demo/
  MQTT:     $DEMO_MQTT_HOST:$DEMO_MQTT_PORT ($DEMO_MQTT_CONTAINER if Docker is needed)
  backend:  $DEMO_BACKEND_HOST:$DEMO_BACKEND_PORT
  frontend: $DEMO_FRONTEND_URL
  interval: ${DEMO_PUBLISH_INTERVAL}s per simulator cycle

Useful overrides (relative paths resolve from the backend repository):
  DEMO_RUNTIME_DIR=.demo
  DEMO_FRONTEND_ROOT=../smartegrid-dashboard/smartegrid-dashboard
  DEMO_PUBLISH_INTERVAL=5
  DEMO_MQTT_PORT=1888
  DEMO_BACKEND_PORT=18006
  DEMO_FRONTEND_PORT=5176
  DEMO_PYTHON=.venv/bin/python

If the template is absent, recreate it with:
  $DEMO_PYTHON scripts/create_demo_template.py
EOF
}

command="${1:-start}"
case "$command" in
  start|restart)
    start_demo
    ;;
  reset)
    DEMO_START_REPLAY=0 start_demo
    ;;
  stop)
    validate_scope
    require_command lsof
    stop_simulator
    stop_backend
    stop_frontend
    log "managed demo processes stopped; database and MQTT broker preserved"
    ;;
  status)
    status_demo
    ;;
  help|-h|--help)
    usage
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
