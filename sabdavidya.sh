#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${PORT:-3189}"
LOG_DIR="$APP_DIR/logs"
PID_FILE="$LOG_DIR/server.pid"
LOG_FILE="$LOG_DIR/server.log"

mkdir -p "$LOG_DIR"

is_running() {
  [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

case "${1:-start}" in
  start)
    if is_running; then
      echo "Śabdavidyā is already running (PID $(cat "$PID_FILE")) at http://127.0.0.1:$PORT"
      exit 0
    fi
    cd "$APP_DIR"
    PY="$APP_DIR/.venv/bin/python3"
    [ -x "$PY" ] || PY="$(command -v python3)"
    nohup "$PY" -m uvicorn server.main:app \
      --host 127.0.0.1 --port "$PORT" \
      > "$LOG_FILE" 2>&1 < /dev/null &
    echo $! > "$PID_FILE"
    sleep 1
    if is_running; then
      echo "Started Śabdavidyā in background (PID $(cat "$PID_FILE")) -> http://127.0.0.1:$PORT"
    else
      echo "Failed to start. Last log lines:"
      tail -n 20 "$LOG_FILE"
      rm -f "$PID_FILE"
      exit 1
    fi
    ;;

  stop)
    if is_running; then
      PID="$(cat "$PID_FILE")"
      kill "$PID" && rm -f "$PID_FILE"
      echo "Stopped Śabdavidyā (PID $PID)."
    else
      rm -f "$PID_FILE"
      echo "Śabdavidyā is not running."
    fi
    ;;

  restart)
    "$0" stop
    sleep 1
    "$0" start
    ;;

  status)
    if is_running; then
      echo "Running (PID $(cat "$PID_FILE")) -> http://127.0.0.1:$PORT"
    else
      echo "Stopped."
    fi
    ;;

  logs)
    tail -n 40 -f "$LOG_FILE"
    ;;

  *)
    echo "Usage: $0 {start|stop|restart|status|logs}"
    exit 1
    ;;
esac