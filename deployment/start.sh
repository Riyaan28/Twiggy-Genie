#!/usr/bin/env bash
set -euo pipefail

# Run forward-only database migrations on startup.
alembic upgrade head

case "${SEED_ON_START:-true}" in
  true)
    python -m app.seed
    ;;
  checksum)
    python -m app.seed --check-checksum
    ;;
  false)
    ;;
  *)
    echo "Unknown SEED_ON_START value: ${SEED_ON_START}" >&2
    exit 1
    ;;
esac

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips="*"
