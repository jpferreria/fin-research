#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8765}"
PID_FILE="${ROOT_DIR}/data/fms-ui.pid"
LOG_FILE="${ROOT_DIR}/data/fms-ui.log"
URL="http://${HOST}:${PORT}/"

find_running_pid() {
  if [[ -f "${PID_FILE}" ]]; then
    local pid
    pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      echo "${pid}"
      return 0
    fi
  fi

  # Fallback: detect a listener already bound to PORT
  local port_pid
  port_pid="$(lsof -tiTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null | head -n 1 || true)"
  if [[ -n "${port_pid}" ]]; then
    echo "${port_pid}"
    return 0
  fi

  return 1
}

cmd_start() {
  local pid
  if pid="$(find_running_pid)"; then
    echo "FMS Data UI is already running (PID ${pid}) at ${URL}"
    return 0
  fi

  mkdir -p "${ROOT_DIR}/data"
  cd "${ROOT_DIR}"
  nohup uv run --no-sync fms ui --host "${HOST}" --port "${PORT}" > "${LOG_FILE}" 2>&1 < /dev/null &
  pid=$!
  echo "${pid}" > "${PID_FILE}"

  sleep 0.6
  if kill -0 "${pid}" 2>/dev/null; then
    echo "Started FMS Data UI (PID ${pid}) at ${URL}"
    echo "Logs: ${LOG_FILE}"
  else
    rm -f "${PID_FILE}"
    echo "Failed to start FMS Data UI. Recent log output:" >&2
    cat "${LOG_FILE}" >&2 || true
    return 1
  fi
}

cmd_status() {
  local pid
  if pid="$(find_running_pid)"; then
    echo "FMS Data UI is RUNNING (PID ${pid}) at ${URL}"
    return 0
  else
    rm -f "${PID_FILE}"
    echo "FMS Data UI is STOPPED (port ${PORT})"
    return 1
  fi
}

cmd_stop() {
  local pid
  if ! pid="$(find_running_pid)"; then
    rm -f "${PID_FILE}"
    echo "FMS Data UI is already stopped."
    return 0
  fi

  kill "${pid}" 2>/dev/null || true
  for _ in {1..20}; do
    if ! kill -0 "${pid}" 2>/dev/null; then
      break
    fi
    sleep 0.1
  done

  if kill -0 "${pid}" 2>/dev/null; then
    kill -9 "${pid}" 2>/dev/null || true
  fi

  rm -f "${PID_FILE}"
  echo "Stopped FMS Data UI (PID ${pid})."
}

cmd_logs() {
  if [[ -f "${LOG_FILE}" ]]; then
    tail -n 40 "${LOG_FILE}"
  else
    echo "No log file found at ${LOG_FILE}"
  fi
}

case "${1:-}" in
  start)   cmd_start ;;
  stop)    cmd_stop ;;
  status)  cmd_status ;;
  restart) cmd_stop && cmd_start ;;
  logs)    cmd_logs ;;
  *)
    echo "Usage: $0 {start|status|stop|restart|logs}" >&2
    exit 2
    ;;
esac
