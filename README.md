# Twiggy Genie

**Safety-first food discovery and ordering, with a conversational assistant and an authenticated MCP interface.**

[![CI](https://github.com/Riyaan28/Twiggy-Genie/actions/workflows/ci.yml/badge.svg)](https://github.com/Riyaan28/Twiggy-Genie/actions/workflows/ci.yml)
![Python 3.12–3.13](https://img.shields.io/badge/Python-3.12--3.13-3776AB)
![React 19](https://img.shields.io/badge/React-19-149ECA)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-4169E1)

Twiggy Genie is a web implementation of the food-ordering brief. A customer can browse a fixed catalogue, apply dietary and allergy constraints, manage a cart, explicitly approve an order preview, and follow a simulated order. The same commerce rules are available to Genie, a bounded LangGraph assistant, and to authenticated external clients through the Model Context Protocol (MCP).

> **Scope:** Twiggy is a fictional delivery service backed by a fixed competition dataset. The app does not connect to restaurants, payment processors, couriers, maps, or a real delivery network.

## Why this project

Ordering in natural language is convenient, but an assistant can misread a constraint, act on untrusted catalogue text, or place an order without clear consent. Twiggy puts eligibility, prices, cart state, and order authorization in backend services and PostgreSQL. Genie interprets and explains; deterministic application code chooses the next step, and a human approval gate is required before placement.

## Features

- Account signup, login, profile preferences, and per-user data isolation.
- Restaurant and menu discovery over the included dataset: 120 restaurants, 3,000 dishes, six cities, and 40 sample intents.
- Restaurant, cuisine, dish, price, spice, ETA, availability, diet, and allergen-aware filtering.
- Single-restaurant carts, validated checkout previews, expiring one-use confirmation, high-value acknowledgement, order history, cancellation, and live status updates.
- Genie chat with conversational context, English/Hindi/Hinglish handling, clarification, recommendation cards, tool traces, and a human-in-the-loop order gate.
- Group orders with invite links, guest or account participants, participant-specific eligibility checks, versioned shared carts, leader-only checkout, and SSE updates.
- Eight public authenticated MCP tools backed by the same commerce services used by REST.
- Contextual suggestions ranked by time, preferences, and best-effort Open-Meteo weather data.
- Deterministic fake/replay evaluation and optional live REST/MCP evaluation modes.

## Screenshots and demo

Product screenshots are not currently checked into the repository. Add current UI captures here when available; the images under [`docs/reference/`](docs/reference/) are source-brief material, not product screenshots.

## System at a glance

```mermaid
flowchart LR
  C[Customer browser] --> UI[React and TypeScript SPA]
  UI -->|REST and SSE| API[FastAPI application]
  MCPClient[External MCP client] -->|Streamable HTTP, bearer token| MCP[Public MCP server]
  API -->|Genie turns| Graph[Eight-node LangGraph]
  Graph -->|In-process MCP client| Private[Private Genie tool server]
  API --> Services[Shared services and policies]
  MCP --> Registry[Validated tool registry]
  Private --> Registry
  Registry --> Services
  Services --> DB[(PostgreSQL)]
  Graph --> Checkpoint[(PostgreSQL checkpoints)]
  Graph --> LLM[Configured LLM providers]
  Services --> Weather[Open-Meteo, optional input]
```

The private Genie MCP server is an **in-process** server, not an HTTP endpoint. Both MCP surfaces use one tool registry; the REST routers call the same domain services directly. See [ARCHITECTURE.md](ARCHITECTURE.md) for the component, data, security, and sequence diagrams.

## Main user journeys

### Individual order

1. Sign in and set city, diet, allergens, delivery location, and optional budget.
2. Browse restaurants or ask Genie for a recommendation.
3. Add or change cart items. Backend checks eligibility, restaurant availability, quantity, budget, and the single-restaurant rule.
4. Review the order preview. The server issues a short-lived confirmation bound to the cart snapshot.
5. Confirm explicitly; an order over the configured high-value threshold also requires acknowledgement.
6. Track the simulated lifecycle. Orders progress when read or streamed; no background worker is involved.

### Group order

1. A signed-in leader creates a group for one restaurant and shares the invitation link.
2. Participants join with the link and add items. Each participant’s own restrictions are applied to their items.
3. The leader reviews the versioned shared cart, previews, and confirms the merged order.
4. Active members see updates over SSE. The public invite stream contains a limited summary; the authenticated shared-cart stream requires account membership.

### Genie and MCP

Genie accepts text and browser speech input, interprets the request into a validated intent, and executes code-selected actions through the private MCP gateway. It does not let the model call tools or approve placement. For external integrations, a bearer token with the `mcp` scope authenticates the Streamable HTTP server at `/mcp`.

The public tools are:

`search_restaurants` · `get_menu` · `add_to_cart` · `view_cart` · `preview_order` · `place_order` · `track_order` · `cancel_order`

The private Genie registry also includes `replace_cart_item`, `get_recommendations`, `get_usual_orders`, `create_group_order`, `get_group_summary`, `preview_group_order`, and `place_group_order`. These are not exposed at `/mcp`.

## Technology stack

| Technology | Purpose in this repository |
| --- | --- |
| Python 3.12–3.13, FastAPI, Uvicorn | Async backend, REST adapters, SSE streams, and serving the built SPA |
| Pydantic and pydantic-settings | Request/response validation, shared contracts, and environment-driven settings |
| SQLAlchemy async, psycopg 3, PostgreSQL | Persistence and transaction-bound business operations; PostgreSQL is also used by the LangGraph checkpointer |
| Alembic | Versioned database schema migrations |
| LangGraph and LangChain Core | Explicit eight-node conversation workflow, interrupt/resume, state, and message types |
| Official Python MCP SDK | Authenticated Streamable HTTP tools and the in-process Genie MCP client |
| React 19, TypeScript, React Router | Browser UI, navigation, generated API types, and local interaction state |
| Vite, Tailwind CSS, Motion, Lucide | Frontend build/development, styling, animation, and icons |
| Open-Meteo | Best-effort weather context for eligible-dish suggestions |
| Docker Compose and Docker | Local PostgreSQL/application stack and multi-stage production image |
| pytest, Vitest, Testing Library, Ruff, mypy, ESLint | Backend/frontend tests, linting, and type checking |

The Python compatibility range is defined in [`backend/pyproject.toml`](backend/pyproject.toml); frontend versions and commands are in [`frontend/package.json`](frontend/package.json). The container build uses Node 22 and Python 3.13.

## Repository layout

```text
.
├── .github/workflows/ci.yml       CI: PostgreSQL-backed backend, frontend, audits
├── backend/
│   ├── app/
│   │   ├── agent/                 LangGraph graph, nodes, prompts, state, LLM router
│   │   ├── api/routers/           REST and SSE endpoints
│   │   ├── core/                  Settings, identity, errors, clocks, safety helpers
│   │   ├── db/                    Async engine, metadata, unit of work
│   │   ├── evaluation/            Fake/replay/live harness, oracle, runner
│   │   ├── mcp/                   Public/private MCP, tool registry and gateway
│   │   ├── middleware/            Request IDs, body limit, headers, error handling
│   │   ├── models/                SQLAlchemy database models
│   │   ├── policies/              Eligibility, ETA, lifecycle, suggestion rules
│   │   ├── repositories/          Caller-scoped persistence boundaries
│   │   ├── schemas/               Pydantic API and tool contracts
│   │   ├── seed/                  Dataset validation and idempotent import
│   │   └── services/              Auth, catalogue, cart, order, group, agent support
│   ├── migrations/versions/       Alembic schema migrations
│   ├── tests/                     Agent, contract, data, integration, security, unit
│   ├── pyproject.toml             Python version and quality-tool configuration
│   ├── requirements*.txt          Human-readable dependency inputs
│   └── requirements*.lock         Hash-pinned dependency locks
├── data/twiggy_genie_v1/           Original JSON/CSV catalogue and intent fixtures
├── deployment/start.sh             Migrate, seed, then start one Uvicorn worker
├── diagrams/                       Mermaid source diagrams accompanying the SRS
├── docs/
│   ├── Twiggy_Genie_W5_Complete_SRS.md
│   ├── deployment.md, deviations.md, progress.md
│   ├── eval/                       Evaluation plan and checked-in result
│   ├── reference/                  Source-brief images
│   └── third-party-notices.md
├── frontend/
│   ├── public/                     Static public assets and brand assets
│   ├── src/
│   │   ├── App.tsx                 Route composition and Genie workspace
│   │   ├── Shopping.tsx, Screens.tsx
│   │   ├── components/             Browse, group, order, preferences, shared UI
│   │   ├── services/api.ts         Bearer API helper and error parsing
│   │   ├── styles/                 Application styles
│   │   └── types/types.gen.ts      Generated OpenAPI contracts
│   └── tests/                      Vitest and Testing Library tests
├── scripts/                        OpenAPI type generation and secret-format scan
├── ARCHITECTURE.md                 Current code-oriented system design
├── Dockerfile, docker-compose.yml  Container build and local services
├── Makefile                        Common development and verification targets
└── render.yaml                     Render deployment blueprint
```

## Local setup

### Requirements

- Python 3.12 or 3.13.
- Node.js 22 (or a Vite-compatible Node 20.19+ runtime) and npm.
- Docker Desktop for the easiest PostgreSQL setup.
- At least one configured LLM provider key and model ID for live Genie turns. Catalogue, cart, and other non-LLM functionality can be exercised without an LLM provider.

### Option A: Docker Compose

From the repository root, create a local environment file and replace the placeholder `TOKEN_PEPPER` with a freshly generated value:

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put the generated value in `.env`, then start the PostgreSQL and application containers:

```powershell
docker compose up --build
```

The app serves the frontend and API at `http://localhost:8000`. Check liveness and database readiness:

```powershell
Invoke-RestMethod http://localhost:8000/healthz
Invoke-RestMethod http://localhost:8000/readyz
```

`/healthz` does not query the database; `/readyz` runs a database readiness query.

### Option B: backend and Vite separately

Create `.env` as above, then start the local database:

```powershell
docker compose up -d db
```

In a backend terminal, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r backend/requirements-dev.lock
Set-Location backend
python -m alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Vite serves the UI at `http://localhost:5173` and proxies `/api`, `/mcp`, `/healthz`, and `/readyz` to `http://localhost:8000`. Set `VITE_API_PROXY_TARGET` in the frontend environment when the backend runs elsewhere.

In development, OpenAPI is available at `http://localhost:8000/docs` unless `ENABLE_DOCS=false`.

## Configuration

[`\.env.example`](.env.example) is the checked-in environment-variable reference. Set real secrets only in the untracked local `.env` or your deployment provider’s secret manager.

| Variable group | Important names | Notes |
| --- | --- | --- |
| Core | `APP_ENV`, `DATABASE_URL`, `TOKEN_PEPPER`, `ALLOWED_ORIGINS`, `PUBLIC_BASE_URL`, `RENDER_EXTERNAL_HOSTNAME`, `ENABLE_DOCS` | `TOKEN_PEPPER` must be at least 32 random bytes; production rejects placeholders and enabled test hooks. |
| LLM | `LLM_PROVIDER_ORDER`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, matching `LLM_MODEL_*`, `LLM_TIMEOUT`, `LLM_MAX_TURN_SECONDS` | `LlmRouter` currently uses Gemini, Groq, and OpenRouter in configured order. |
| Commerce | `CONFIRMATION_TTL_SECONDS`, `HIGH_VALUE_THRESHOLD`, `MAX_QTY_PER_LINE`, `STRICT_OPEN_HOURS` | Backend services remain authoritative for validation. |
| Simulator/data | `SIM_TIME_SCALE`, `CANCEL_WINDOW_SECONDS`, `SEED_ON_START`, `DATASET_DIR` | The seed command validates and imports the dataset; the deployment script runs it on startup according to `SEED_ON_START`. |
| Evaluation/operations | `EVAL_TOKEN_ENABLED`, `EVAL_USER_CAP`, `ENABLE_TEST_HOOKS`, `TEST_HOOK_KEY`, `LOG_LEVEL` | Keep test hooks disabled in production. |

`OLLAMA_BASE_URL`, `VOICE_SERVER_STT`, `WEATHER_ENABLED`, and `WEATHER_CACHE_MINUTES` are present in settings but are not wired into the corresponding runtime paths yet. Weather suggestions currently attempt Open-Meteo with a fixed 30-minute cache; browser speech is client-side. See [known limitations](#current-limitations-and-follow-up).

## API and MCP

The canonical REST contract is generated from FastAPI’s OpenAPI document. The main surfaces are:

| Surface | Representative routes |
| --- | --- |
| Authentication | `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout` |
| Profile and personal MCP tokens | `GET /api/me`, `GET/PATCH /api/me/profile`, `POST/GET/DELETE /api/me/tokens` |
| Public catalogue | `GET /api/public/cities`, `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`, `GET /api/dishes`, `GET /api/suggestions` |
| Cart and orders | `/api/cart`, `/api/cart/items`, `/api/orders/preview`, `/api/orders`, `/api/orders/{id}`, `/api/orders/{id}/events` |
| Genie conversations | `POST /api/conversations`, `GET /api/conversations/{id}`, `GET /api/conversations/{id}/messages`, `POST /api/conversations/{id}/turns` |
| Group ordering | `/api/groups/*` for account members and `/api/g/{token}/*` for invite participants |
| Evaluation and health | `POST /api/eval/token`, `GET /healthz`, `GET /readyz` |
| External MCP | `POST /mcp` using Streamable HTTP and a bearer token |

For an external MCP client, sign in or create a personal token with `POST /api/me/tokens`, then configure the MCP server URL as `http://localhost:8000/mcp` and send `Authorization: Bearer <token>`. Tokens are shown only when created; treat them as secrets. The server uses opaque bearer tokens, not OAuth login. See [`docs/mcp-inspector.md`](docs/mcp-inspector.md) for the Inspector checklist and [`ARCHITECTURE.md`](ARCHITECTURE.md#9-mcp-server-and-tools) for public/private tool details.

## Tests, linting, and evaluation

Backend integration tests use PostgreSQL. Start the Compose database and configure the local environment before running the full backend suite.

```powershell
Set-Location backend
python -m pytest tests/ -q
ruff check .
ruff format --check .
mypy app tests
lint-imports
```

Frontend checks:

```powershell
Set-Location frontend
npm test -- --run
npm run lint
npm run build
```

From a shell with GNU Make, `make test`, `make lint`, `make verify-data`, `make contracts`, and `make audit` provide common workflows. The GitHub Actions workflow runs the PostgreSQL-backed backend checks, frontend checks/build, generated OpenAPI type verification, dependency audits, and a credential-format scan.

The harness supports `fake`, `replay`, and `live` modes:

```powershell
Set-Location backend
python -m app.evaluation --intents core25 --mode fake
python -m app.evaluation --intents all40 --mode replay
```

The checked-in [`docs/eval/latest.md`](docs/eval/latest.md) reports 25/25 fixture-based fake results and zero recorded safety violations. These are **not live-model or production measurements**. A provider-backed live `core25` and `all40` run has not been recorded.

## Deployment

The repository includes a multi-stage [`Dockerfile`](Dockerfile), a local [`docker-compose.yml`](docker-compose.yml), a Render blueprint in [`render.yaml`](render.yaml), and a runbook in [`docs/deployment.md`](docs/deployment.md). The production image builds the Vite SPA, runs as a non-root user, applies Alembic migrations, performs the configured seed action, and starts one Uvicorn worker.

The configured hosting target is a Render Docker web service with an external PostgreSQL database such as Neon. Set `DATABASE_URL`, `TOKEN_PEPPER`, `ALLOWED_ORIGINS`, `PUBLIC_BASE_URL`, `RENDER_EXTERNAL_HOSTNAME`, and the selected LLM keys/model IDs in the host’s secret environment settings. The repository documents a deployment path; a live production deployment and cold-start verification are still pending.

## Security and safety

- Passwords use Argon2id; opaque bearer tokens are stored as HMAC-SHA256 hashes keyed by `TOKEN_PEPPER`.
- REST and MCP identity is derived from a verified bearer token, not from request fields. Repositories scope user-owned data to the authenticated caller.
- MCP calls require the `mcp` scope and pass through Pydantic input/output validation, the shared registry, and service-level authorization.
- One shared eligibility policy checks declared allergens, diet, restaurant availability, and operating hours at catalogue and order boundaries. Dataset tags cannot guarantee absence of cross-contamination.
- Order placement requires an unexpired server confirmation matching the current cart/group snapshot. It is atomically consumed once and may require high-value acknowledgement.
- Request-size limits, CORS, security headers, request IDs, rate limits, safe error handling, and audit records are implemented centrally.
- Restaurant descriptions and user text are untrusted. The model does not directly invoke tools; the graph constructs validated tool arguments and backend services recheck them.

## Current limitations and follow-up

- Orders are simulated; payment, restaurant acceptance, courier dispatch, live GPS, and fulfillment integrations do not exist.
- The catalogue is seeded and read-only outside explicitly gated development/test hooks.
- Voice recognition uses browser speech APIs and browser support/network behavior varies. Server-side STT is not implemented despite a placeholder setting.
- LLM operation requires a supported configured provider; provider credentials and live-model quality are environment-dependent. Ollama is not currently used by `LlmRouter`.
- Open-Meteo is best-effort. If unavailable, suggestions fall back to time and stored preference signals; the weather toggle/cache settings are not currently consumed.
- The evaluation result checked into the repository is deterministic fake-mode evidence. Live provider-backed and production results remain outstanding.
- Rate limiting and some stream coordination are process-local; deployment is intentionally configured for one Uvicorn worker. Multi-instance scaling requires shared coordination.
- Render/Neon deployment and provider-backed acceptance remain unverified; see [`docs/progress.md`](docs/progress.md) and [`docs/deviations.md`](docs/deviations.md).

## Contributing, source specification, and license

The source specification is [`docs/Twiggy_Genie_W5_Complete_SRS.md`](docs/Twiggy_Genie_W5_Complete_SRS.md). [`docs/progress.md`](docs/progress.md) records implementation evidence and outstanding work; [`docs/deviations.md`](docs/deviations.md) records decisions and conflicts. There is no repository-level `CONTRIBUTING.md` or `LICENSE` file, so no project-wide contribution policy or license is asserted here. Third-party attribution currently recorded by the repository is in [`docs/third-party-notices.md`](docs/third-party-notices.md).

For changes, keep pull requests focused, add or update tests for behavior changes, and update the directly related documentation.
