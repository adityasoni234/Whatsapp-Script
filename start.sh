#!/usr/bin/env bash
# One-command local start:  ./start.sh          → builds UI if needed, serves everything on http://127.0.0.1:8000
#                           ./start.sh dev      → backend + Vite dev server (hot reload) on http://127.0.0.1:5173
#                           ./start.sh test     → run all automated tests
set -euo pipefail
cd "$(dirname "$0")"
MODE="${1:-prod}"
PORT="${WA_PORT:-8000}"

pick_python() {
  for p in python3.12 python3.13 python3.11 python3.10 python3; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info < (3,15) else 1)' 2>/dev/null; then
      echo "$p"; return
    fi
  done
  echo "Python 3.10–3.14 is required (3.12 recommended)." >&2; exit 1
}

export WA_ALLOWED_ORIGINS="${WA_ALLOWED_ORIGINS:-https://whatsapp-d8c76.web.app,https://whatsapp-d8c76.firebaseapp.com}"
if [ ! -x .venv/bin/python ]; then
  echo "▸ Creating virtualenv…"; "$(pick_python)" -m venv .venv
fi
if [ ! -f .venv/.deps-installed ] || [ backend/requirements-dev.txt -nt .venv/.deps-installed ]; then
  echo "▸ Installing backend dependencies…"
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r backend/requirements-dev.txt
  touch .venv/.deps-installed
fi
if [ ! -f .venv/.chromium-installed ]; then
  echo "▸ Installing Playwright Chromium (one time, ~150 MB)…"
  .venv/bin/python -m playwright install chromium
  touch .venv/.chromium-installed
fi
command -v npm >/dev/null 2>&1 || { echo "Node.js 18+ (npm) is required." >&2; exit 1; }
if [ ! -d frontend/node_modules ]; then echo "▸ Installing frontend dependencies…"; (cd frontend && npm install --no-audit --no-fund); fi

if [ "$MODE" = "test" ]; then
  .venv/bin/python -m pytest -q
  (cd frontend && npx vitest run)
  exit 0
fi

mkdir -p data && chmod 700 data
if [ "$MODE" = "dev" ]; then
  echo "▸ Starting backend on 127.0.0.1:$PORT and Vite on http://127.0.0.1:5173"
  (cd backend && ../.venv/bin/python main.py) &
  BACK=$!
  trap 'kill $BACK 2>/dev/null || true' EXIT INT TERM
  for _ in $(seq 1 50); do [ -s data/.api_token ] && break; sleep 0.2; done
  (cd frontend && npm run dev)
else
  if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html -newer frontend/dist/index.html -print -quit)" ]; then
    echo "▸ Building frontend…"; (cd frontend && npm run build --silent)
  fi
  echo "▸ Open http://127.0.0.1:$PORT  (Ctrl+C to quit)"
  cd backend && exec ../.venv/bin/python main.py
fi
