# Twiggy Genie

Twiggy Genie is Workflow 5, a safety-first food discovery and ordering assistant built around the original Twiggy Genie competition dataset. It combines a React web application, a typed FastAPI service, a PostgreSQL database, a LangGraph conversational workflow, and an authenticated MCP server in one deployable service.

The system helps a user discover restaurants, filter dishes by location and preferences, manage a cart, review an order, place it with explicit confirmation, follow its simulated status, and use Genie for natural-language assistance. Allergen protection, diet rules, budget limits, restaurant hours, authentication, and confirmation gates are enforced in backend services and database transactions.

## Product capabilities

- Account creation, login, bearer-token sessions, and profile preferences.
- Restaurant and dish discovery across the original dataset.
- City, cuisine, dish, vegetarian, price, and spice filters.
- Allergen-aware and diet-aware eligibility decisions.
- Cart updates with quantity and restaurant consistency rules.
- Atomic checkout with a preview, confirmation expiry, stale-cart detection, and high-value acknowledgement.
- Simulated order lifecycle with order-status streaming and cancellation rules.
- Genie chat with checkpointed LangGraph turns, tool trace events, buffered SSE token streaming, language hints, and approval interrupts.
- Authenticated public MCP access with exactly eight public tools.
- Evaluation hooks and deterministic replay support for the competition contract.
- Responsive web UI with dark mode, restaurant cards, cart, orders, and Genie workspace.

## High-level design

```mermaid
flowchart LR
    U[User] --> SPA[React SPA\nVite build]
    SPA --> API[FastAPI single process]
    API --> AUTH[Auth and profiles]
    API --> CAT[Catalogue and eligibility]
    API --> COM[Cart, confirmation and orders]
    API --> CONV[Conversation REST and SSE]
    API --> MCP[Public MCP /mcp]
    CONV --> GRAPH[LangGraph Workflow 5]
    GRAPH --> REG[Shared Tool Registry]
    MCP --> REG
    REG --> SVC[Domain services and policies]
    SVC --> DB[(PostgreSQL / Neon)]
    GRAPH --> CP[(Postgres checkpoints)]
    GRAPH --> LLM[Configured LLM providers]
```

The deployment topology is intentionally small. Render runs one Uvicorn worker and Neon provides PostgreSQL. The single process preserves the in-memory rate limiter and SSE fan-out behavior required by Workflow 5. `/healthz` does not touch PostgreSQL. `/readyz` performs a database readiness query.

### Request and policy flow

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant Graph as LangGraph
    participant Tools as Tool Registry
    participant DB as PostgreSQL
    participant Model as LLM provider

    Browser->>API: POST /api/conversations/{id}/turns
    API->>Graph: invoke with caller context and thread_id
    Graph->>DB: load profile, cart, history and checkpoint
    Graph->>Model: interpret or phrase bounded text
    Graph->>Tools: call validated domain tool
    Tools->>DB: apply policy and transaction
    DB-->>Tools: safe result
    Tools-->>Graph: facts and trace
    Graph-->>API: SSE progress, tool, token, interrupt, done
    API-->>Browser: streamed conversation events
```

### LangGraph workflow

The graph has eight frozen nodes. `load_and_sniff` loads trusted context and detects language and safety terms. `understand` extracts a bounded intent. `route` selects a deterministic branch. `clarify_gate` asks for missing information. `act` calls validated tools. `human_gate` pauses for explicit approval. `place` performs the guarded order placement. `respond` produces a facts-first response with a deterministic fallback.

The model interprets and phrases. The graph controls workflow. Domain services, policies, and PostgreSQL decide what is allowed. Safety behavior never depends solely on a prompt.

## Repository layout

```text
docs/                         SRS, progress, deviations, deployment runbook
data/                         Original competition dataset and checksums
diagrams/                     Mermaid architecture and sequence sources
backend/
  app/api/                    REST routers and SSE endpoints
  app/agent/                  LangGraph state, nodes, policies and checkpoints
  app/core/                   Settings, errors, identity, clocks and middleware
  app/mcp/                    Public MCP transport, auth, registry and tools
  app/models/                 SQLAlchemy models
  app/policies/               Pure safety and ordering policies
  app/repositories/           Database access boundaries
  app/schemas/                Pydantic API contracts
  app/services/               Domain services and transactions
  migrations/                 Alembic migrations
  tests/                      Unit, contract, integration, data and security tests
frontend/
  src/App.tsx                React routes and user flows
  src/services/api.ts         Authenticated API helper and error parsing
  src/styles/index.css        Responsive theme and component styling
  src/types/types.gen.ts      Generated OpenAPI types
deployment/start.sh           Migration, seed and single-worker startup
Dockerfile                    Production image build
render.yaml                   Render Blueprint configuration
docker-compose.yml            Local PostgreSQL and application stack
ARCHITECTURE.md               Detailed architecture summary
```

## Requirements

- Python 3.12 or newer
- Node.js 20 or newer and npm
- Docker Desktop for the complete local stack
- PostgreSQL 15 or newer when running without Docker
- A Neon PostgreSQL URL for hosted deployment
- At least one supported LLM provider for live Genie responses

## Local development

### Option A, Docker Compose

From the repository root, start the database and application.

```bash
docker compose up --build
```

Open `http://localhost:8000`. The compose stack exposes the API and serves the built SPA. Check the service with:

```bash
curl http://localhost:8000/healthz
curl http://localhost:8000/readyz
```

### Option B, separate backend and frontend

Create a local environment file from the template.

```powershell
Copy-Item .env.example .env
```

Set a random `TOKEN_PEPPER` with at least 32 characters. Keep `.env` local and never commit it. Set `DATABASE_URL` to a local PostgreSQL database or a Neon TLS URL.

Run the backend.

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload --port 8000
```

Run the frontend in another terminal.

```bash
cd frontend
npm install
npm run dev
```

The Vite development server runs at `http://localhost:5173` and proxies `/api`, `/mcp`, `/healthz`, and `/readyz` to `http://localhost:8000`. Use another backend target when needed.

```powershell
$env:VITE_API_PROXY_TARGET = 'http://localhost:8002'
npm run dev
```

## Environment configuration

Use `.env.example` as the complete variable reference. The most important production variables are:

| Variable | Purpose |
| --- | --- |
| `APP_ENV` | Set to `production` on Render. |
| `DATABASE_URL` | PostgreSQL URL using the `postgresql+psycopg://` scheme. |
| `TOKEN_PEPPER` | Random secret of at least 32 bytes for token hashing. |
| `ALLOWED_ORIGINS` | Comma-separated browser origins allowed by CORS. |
| `PUBLIC_BASE_URL` | Public HTTPS origin of the deployed service. |
| `RENDER_EXTERNAL_HOSTNAME` | Render hostname without the scheme. |
| `GEMINI_API_KEY` | Gemini provider credential. |
| `GROQ_API_KEY` | Groq provider credential. |
| `OPENROUTER_API_KEY` | OpenRouter provider credential. |
| `LLM_MODEL_GEMINI` | Gemini model identifier. |
| `LLM_MODEL_GROQ` | Groq model identifier. |
| `LLM_MODEL_OPENROUTER` | OpenRouter model identifier. |
| `LLM_PROVIDER_ORDER` | Provider fallback order, such as `gemini,groq,openrouter`. |
| `ENABLE_TEST_HOOKS` | Keep `false` in production. |
| `ENABLE_DOCS` | Enable or disable OpenAPI documentation. |

Provider keys and the database URL belong in Render secret environment variables. They must never be placed in source files, screenshots, or committed configuration.

## API and streaming surfaces

The API documentation is available at `/docs` when `ENABLE_DOCS=true`.

| Surface | Purpose |
| --- | --- |
| `POST /api/auth/signup` | Create an account. |
| `POST /api/auth/login` | Obtain a bearer token. |
| `GET /api/me` | Read the current user and profile. |
| `GET /api/restaurants` | Search restaurants with safety-aware filters. |
| `GET /api/restaurants/{id}/menu` | Read a restaurant menu and eligibility results. |
| `GET /api/cart` | Read the current cart. |
| `POST /api/conversations` | Create a checkpointed Genie conversation. |
| `POST /api/conversations/{id}/turns` | Stream a Genie turn using SSE. |
| `GET /api/orders` | List the user’s orders. |
| `GET /api/orders/{order_no}/events` | Stream order status updates. |
| `GET /healthz` | Database-free liveness check. |
| `GET /readyz` | PostgreSQL readiness check. |
| `POST /mcp` | Authenticated Streamable HTTP MCP transport. |

Conversation streams emit `progress`, `tool_call`, `token`, `interrupt`, and `done` events. The browser must treat an `interrupt` as a confirmation request and show the preview before sending `approve` or `decline`.

## Security and safety model

- Passwords are hashed and bearer tokens are stored as hashes.
- Caller identity is derived from the authenticated token and passed through the request context.
- CORS, security headers, request IDs, body limits, rate limits, and structured error envelopes are enabled centrally.
- Tool names, arguments, and public MCP access are validated before domain execution.
- Allergen and diet restrictions are enforced by catalogue policies and service checks.
- Budget, opening hours, quantity limits, price changes, restaurant consistency, and order transitions are checked in backend code.
- Order placement requires a current preview and explicit confirmation. High-value orders require the additional acknowledgement configured by the SRS.
- Secrets are loaded from environment variables. The repository ignores `.env` files.

## Testing and quality checks

Run backend checks from `backend`.

```bash
python -m pytest tests/ -q
ruff check .
ruff format --check .
mypy app tests
lint-imports
```

Run frontend checks from `frontend`.

```bash
npm run lint
npm test -- --run
npm run build
```

From the repository root, the Makefile provides the common workflows.

```bash
make test
make lint
make verify-data
make contracts
make audit
```

The CI workflow runs backend tests, frontend lint and tests, TypeScript checks, OpenAPI type verification, dependency audits, and the production build.

## Deployment on Render and Neon

The repository includes [`render.yaml`](render.yaml) and [`docs/deployment.md`](docs/deployment.md). Create a Render Blueprint from the repository and set the Neon connection string as the secret `DATABASE_URL`. Set `ALLOWED_ORIGINS`, `PUBLIC_BASE_URL`, and `RENDER_EXTERNAL_HOSTNAME` to the deployed Render origin. Add the provider credentials and model identifiers used for live Genie responses.

`deployment/start.sh` applies migrations, runs the idempotent dataset seed, and starts one Uvicorn worker. Render uses `/healthz` for liveness. Use `/readyz` after deployment to verify that Neon is reachable.

## Operational notes

The free Render service sleeps after inactivity and Neon can scale to zero. The first request after idle can therefore take longer. The health endpoint avoids database work. Use the readiness endpoint when measuring a cold start. Keep the single worker because the application uses in-memory rate limiting and streaming coordination.

Changing `TOKEN_PEPPER` invalidates existing bearer tokens. Changing dataset files requires a deliberate seed and integrity verification. Keep the original dataset IDs and source files intact.

## Documentation and project governance

- [`ARCHITECTURE.md`](ARCHITECTURE.md) contains the detailed architecture summary and import boundaries.
- [`docs/Twiggy_Genie_W5_Complete_SRS.md`](docs/Twiggy_Genie_W5_Complete_SRS.md) is authoritative for requirements.
- [`docs/progress.md`](docs/progress.md) records phase completion and verification evidence.
- [`docs/deviations.md`](docs/deviations.md) records conflicts, decisions, and unresolved items.
- [`reference/`](reference/) contains the original competition problem statement.
- [`diagrams/`](diagrams/) contains the Mermaid source diagrams.

## License and competition data

This repository is an implementation of the Twiggy Genie Workflow 5 competition specification. Dataset ownership, licensing, and permitted use follow the original competition materials in `reference/` and `data/`.
