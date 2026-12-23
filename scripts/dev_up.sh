#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
docker compose up -d db
python scripts/wait_for_db.py
echo "Database ready. Start backend and frontend with 'make dev' or run uvicorn + npm run dev."
