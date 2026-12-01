#!/usr/bin/env bash
# Start Django (auth), FastAPI (analytics) and the Vite frontend together.
# Works in Git Bash on Windows and in bash on Linux/macOS. Ctrl+C stops all three.
#
# Virtualenvs (override with env vars, paths relative to the service dir or absolute):
#   DJANGO_VENV   default: backend/django_service/.venv-dev, else .venv
#   FASTAPI_VENV  default: backend/fastapi_service/.venv, else .venv-thesis-check
# Ports: FRONTEND_PORT (5173), DJANGO_PORT (8000), FASTAPI_PORT (8001); a busy port is
# skipped and the next free one is used.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DJANGO_DIR="$ROOT_DIR/backend/django_service"
FASTAPI_DIR="$ROOT_DIR/backend/fastapi_service"
FRONTEND_DIR="$ROOT_DIR/frontend"

# Print the python executable of the first existing venv among the arguments.
venv_python() {
  local base="$1"; shift
  local venv
  for venv in "$@"; do
    [[ -z "$venv" ]] && continue
    [[ "$venv" != /* && ! "$venv" =~ ^[A-Za-z]: ]] && venv="$base/$venv"
    if [[ -x "$venv/Scripts/python.exe" ]]; then echo "$venv/Scripts/python.exe"; return 0; fi
    if [[ -x "$venv/bin/python" ]]; then echo "$venv/bin/python"; return 0; fi
  done
  return 1
}

DJANGO_PY="$(venv_python "$DJANGO_DIR" "${DJANGO_VENV:-}" .venv-dev .venv)" || {
  echo "No Django virtualenv found. Create one:" >&2
  echo "  cd backend/django_service && python -m venv .venv-dev && .venv-dev/Scripts/pip install -r ../requirements-django.txt" >&2
  exit 1
}
FASTAPI_PY="$(venv_python "$FASTAPI_DIR" "${FASTAPI_VENV:-}" .venv .venv-thesis-check)" || {
  echo "No FastAPI virtualenv found. Create one:" >&2
  echo "  cd backend/fastapi_service && python -m venv .venv && .venv/Scripts/pip install -r ../requirements-fastapi-dev.txt" >&2
  exit 1
}

is_port_in_use() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    lsof -n -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
  else
    netstat -an 2>/dev/null | grep -q "[:.]${port}[[:space:]].*LISTEN"
  fi
}

pick_free_port() {
  local port="${1}"
  while is_port_in_use "$port"; do
    port=$((port + 1))
  done
  echo "$port"
}

cleanup() {
  if [[ -n "${DJANGO_PID:-}" ]]; then kill "$DJANGO_PID" 2>/dev/null || true; fi
  if [[ -n "${FASTAPI_PID:-}" ]]; then kill "$FASTAPI_PID" 2>/dev/null || true; fi
  if [[ -n "${FRONTEND_PID:-}" ]]; then kill "$FRONTEND_PID" 2>/dev/null || true; fi
  wait 2>/dev/null || true
}

trap cleanup EXIT INT TERM

# Choose ports that won't collide with already running services.
FRONTEND_PORT="$(pick_free_port "${FRONTEND_PORT:-5173}")"
DJANGO_PORT="$(pick_free_port "${DJANGO_PORT:-8000}")"
FASTAPI_PORT="$(pick_free_port "${FASTAPI_PORT:-8001}")"
# Avoid self-collision if both defaults resolve to the same free port.
if [[ "${FASTAPI_PORT}" == "${DJANGO_PORT}" ]]; then
  FASTAPI_PORT="$(pick_free_port "$((FASTAPI_PORT + 1))")"
fi

# Keep CORS aligned with the actual Vite port.
FRONTEND_ORIGINS="http://localhost:${FRONTEND_PORT},http://127.0.0.1:${FRONTEND_PORT},http://localhost:5173,http://127.0.0.1:5173"

echo "Using ports: frontend=${FRONTEND_PORT} django=${DJANGO_PORT} fastapi=${FASTAPI_PORT}" >&2
echo "Django python:  ${DJANGO_PY}" >&2
echo "FastAPI python: ${FASTAPI_PY}" >&2

(
  cd "$DJANGO_DIR"
  export DJANGO_CORS_ALLOWED_ORIGINS="$FRONTEND_ORIGINS"
  "$DJANGO_PY" manage.py migrate
  "$DJANGO_PY" manage.py runserver "127.0.0.1:${DJANGO_PORT}"
) &
DJANGO_PID=$!

(
  cd "$FASTAPI_DIR"
  export DJANGO_AUTH_URL="http://127.0.0.1:${DJANGO_PORT}"
  export CORS_ALLOW_ORIGINS="$FRONTEND_ORIGINS"
  "$FASTAPI_PY" -m uvicorn app.main:app --reload --port "${FASTAPI_PORT}"
) &
FASTAPI_PID=$!

(
  cd "$FRONTEND_DIR"
  export VITE_DJANGO_URL="http://127.0.0.1:${DJANGO_PORT}/api"
  export VITE_FASTAPI_URL="http://127.0.0.1:${FASTAPI_PORT}/api/v1"
  npm run dev -- --port "${FRONTEND_PORT}" --host 127.0.0.1
) &
FRONTEND_PID=$!

wait
