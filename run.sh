#!/usr/bin/env bash
# Fleet Guardian AI launcher.
#   ./run.sh            run with the built-in simulator (default)
#   ./run.sh kafka      run against Condense Kafka (reads .env)
#   ./run.sh check      verify Kafka connectivity (reads .env)
#   ./run.sh test       run the test suite
# Optional: PORT=9000 ./run.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$ROOT/backend"
PORT="${PORT:-8000}"
MODE="${1:-sim}"

if [ ! -x "$BACKEND/.venv/bin/python" ]; then
  echo "Creating virtualenv..."
  python3 -m venv "$BACKEND/.venv"
fi
PY="$BACKEND/.venv/bin/python"

# Install/refresh dependencies whenever the requirements files change (or the last install failed).
STAMP="$BACKEND/.venv/.requirements.sha"
WANT="$(cat "$ROOT/requirements.txt" "$ROOT/requirements-dev.txt" | shasum | cut -d' ' -f1)"
if [ ! -f "$STAMP" ] || [ "$(cat "$STAMP")" != "$WANT" ]; then
  echo "Installing dependencies..."
  "$PY" -m pip install --upgrade pip -q
  "$PY" -m pip install -r "$ROOT/requirements-dev.txt"
  echo "$WANT" > "$STAMP"
fi

load_env() {
  if [ -f "$ROOT/.env" ]; then
    set -a; . "$ROOT/.env"; set +a
  else
    echo "No .env found. Run: cp .env.example .env and fill in the KAFKA_* values." >&2
    exit 1
  fi
}

cd "$BACKEND"
case "$MODE" in
  sim)
    export SOURCE=sim
    echo "Fleet Guardian (simulator) -> http://localhost:$PORT"
    exec "$PY" -m uvicorn app.main:app --port "$PORT"
    ;;
  kafka)
    load_env
    export SOURCE=kafka
    echo "Fleet Guardian (Kafka: ${KAFKA_TOPIC:-?}) -> http://localhost:$PORT"
    exec "$PY" -m uvicorn app.main:app --port "$PORT"
    ;;
  check)
    load_env
    exec "$PY" scripts/check_kafka.py
    ;;
  test)
    exec "$PY" -m pytest -q tests
    ;;
  *)
    echo "Usage: $0 [sim|kafka|check|test]" >&2
    exit 2
    ;;
esac
