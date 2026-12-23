#!/usr/bin/env bash
set -euo pipefail

# Regenerate frontend/src/types/types.gen.ts from backend OpenAPI schema.
# Requires a running backend or generates directly from app.main:app.
cd "$(dirname "$0")/.."
OPENAPI_TMP="$(mktemp)"
trap 'rm -f "$OPENAPI_TMP"' EXIT

(cd backend && LOG_LEVEL=WARNING python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > "$OPENAPI_TMP")
(cd frontend && npx openapi-typescript "$OPENAPI_TMP" -o src/types/types.gen.ts)
git diff --exit-code frontend/src/types/types.gen.ts
