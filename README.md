# Twiggy Genie — Workflow 5

AI-native food ordering platform built for **India AI Open, Round 2 — AI Engineer (Build)**.

Twiggy Genie delivers three integrated pieces inside a single modular FastAPI service backed by PostgreSQL:

1. **Twiggy Commerce API** — restaurants, menus, eligibility enforcement, carts, server-minted order confirmations, orders, and lazy status simulation.
2. **Twiggy MCP Server (`/mcp`)** — remote Streamable HTTP MCP server with per-user Bearer token authentication exposing **exactly 8 public tools**.
3. **Genie Web App** — React SPA with streaming chat, visible tool-call trace, live cart panel, and order tracking.

> **Current status** — Phase 5 exposes the eight commerce tools over MCP. See [progress](docs/progress.md) and [deviations](docs/deviations.md).

## Reference Materials

- Primary SRS: [docs/Twiggy_Genie_W5_Complete_SRS.md](docs/Twiggy_Genie_W5_Complete_SRS.md)
- Architecture Summary: [ARCHITECTURE.md](ARCHITECTURE.md)
- Original Problem Statement: `docs/reference/`
- Competition Dataset (read-only): `data/twiggy_genie_v1/` (120 restaurants, 3,000 dishes, 40 intents)
- Mermaid Diagrams: `diagrams/`

## Quick Start

### Prerequisites

- Python 3.13 (3.12 safe fallback; see `docs/deviations.md` DEV-05)
- Node.js LTS (22+) and npm
- Docker & Docker Compose (for local PostgreSQL 16 and container builds)

### Environment Setup

```bash
cp .env.example .env
# Edit .env and set a random TOKEN_PEPPER (never commit .env)
```

Generate a `TOKEN_PEPPER`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put the generated value in `.env` before starting the app. Rotating the pepper invalidates all existing bearer tokens.

### Local Backend (development)

```bash
pip install --require-hashes -r backend/requirements-dev.lock
docker compose up -d db
cd backend
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000
```

Verify liveness:

```bash
curl http://localhost:8000/healthz
# -> {"status":"ok"}
```

### Local Frontend (development)

```bash
cd frontend
npm install
npm run dev
```

### Docker Compose

```bash
docker compose up --build
```

- App: `http://localhost:8000/healthz`
- PostgreSQL 16: `localhost:5432` (`twiggy`/`twiggy`, DB `twiggy`)

### Authentication

Use `POST /api/auth/signup` or `POST /api/auth/login` to obtain a session token.
Send it as `Authorization: Bearer <token>` to `/api/me` and `/api/me/profile`.
Use `POST /api/auth/logout` to revoke the presented token. The public
`POST /api/eval/token` accepts `diet`, `city`, `allergens` and an optional `budget`.
Personal tokens can be managed through `/api/me/tokens` using a session token.

### Connect MCP Inspector

Start the app with the setup above, then create a disposable evaluation token.

```powershell
$base = 'http://localhost:8000'
$eval = Invoke-RestMethod "$base/api/eval/token" -Method Post -ContentType 'application/json' -Body '{"city":"Bengaluru","diet":"veg"}'
npx --yes '@modelcontextprotocol/inspector@2.5.0' --cli "$base/mcp" --transport http --method tools/list --header "Authorization: Bearer $($eval.token)"
```

The list contains eight tools. In the Inspector UI, select Streamable HTTP and
set the same URL and bearer header. Twiggy uses static bearer authentication.
Clients that require an OAuth sign-in flow need a compatible bridge or client.
See [the Inspector walkthrough](docs/mcp-inspector.md).

## Development Commands

| Command | Action |
|---|---|
| `make lint` | Run `ruff check`, `ruff format --check`, `mypy`, `lint-imports`, frontend `tsc` & `eslint` |
| `make test` | Run backend pytest suite and frontend vitest suite |
| `make docker-up` | Start PostgreSQL + app via Docker Compose |
| `make docker-down` | Stop Docker Compose stack |
| `make seed` | *(Phase 1+)* Run idempotent dataset seed |
| `make contracts` | *(Phase 2+)* Regenerate `frontend/src/types/types.gen.ts` from OpenAPI |
| `make eval` | *(Phase 9+)* Run live evaluation harness |

## Test Token for Automated Evaluation

*(To be implemented in Phase 2 — `POST /api/eval/token`)*

## Evaluation Results

<!-- eval-results:start -->
No evaluation run has been recorded yet. Run `make eval` to generate
`docs/eval/latest.md` and refresh this table from the verified result file.
<!-- eval-results:end -->

## Deployed URL

*(To be populated in Phase 11 — note Render free tier sleeps after 15 minutes idle and may take ~60 s to wake; `/healthz` does not touch PostgreSQL.)*
