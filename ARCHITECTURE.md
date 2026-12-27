# Twiggy Genie — Architecture Summary (Workflow 5)

Short architectural reference derived from `docs/Twiggy_Genie_W5_Complete_SRS.md`. In any conflict, the complete SRS takes precedence.

## Implementation status

Phases 0 and 1 have passed local acceptance checks. The current application includes the health route, configuration, middleware, database models, migration, seed and checkpoint initialization. The API, MCP tools and graph described below are the target architecture for later phases.

For each phase, use Chapter 45 for scope, Chapter 47 for handoff rules, and the relevant technical chapters, requirement IDs, tests and diagrams. Phase 2 covers authentication and profiles using Chapters 13.2, 20, 36, 37 and 40, with diagrams D12, D13 and D59. Record evidence and unresolved conflicts in `docs/progress.md` and `docs/deviations.md`.

## 1. Topology

**Workflow 5 (W5)** runs as a **single FastAPI process** (`--workers 1`) backed by a **single PostgreSQL database**:

- **REST API** (`/api/*`) — auth, profile, catalogue, cart, confirmations, orders, simulator, eval, bonus features.
- **Public MCP Server** (`/mcp`) — Streamable HTTP, per-user Bearer token, **exactly 8 public tools**.
- **Private Genie Tool Surface** — 13 tools from the same single `ToolRegistry` (not routed publicly).
- **LangGraph Agent** — 8 frozen nodes (`load_and_sniff`, `understand`, `route`, `clarify_gate`, `act`, `human_gate`, `place`, `respond`); `recover` is a conditional-edge function.
- **React SPA** — Vite build served statically by FastAPI from `backend/app/static/`.

## 2. Three Authorities & Five Enforcement Layers

1. **The model interprets and phrases** (`understand`, `respond`).
2. **The graph decides control flow** (deterministic edges, `human_gate` interrupt).
3. **The backend decides what is allowed** (policies, services, atomic SQL).

A safety rule (allergen, diet, closed restaurant, budget, confirmation) is guaranteed only when enforced in **services/policies** and **PostgreSQL**, never solely in prompts.

## 3. Layering & Import Boundaries

Strict partial order enforced by `import-linter` (`backend/pyproject.toml`):

- `app.api | app.mcp | app.agent | app.evaluation` → `app.services` → `app.repositories` → `app.models`
- `app.services` must not import `app.mcp`, `app.agent`, or `app.api`
- `app.policies` must be pure (no `sqlalchemy`, `httpx`, `fastapi`, or `datetime.now`)
- `app.mcp` must not import `app.api`
- SRS exceptions to enable when the corresponding imports are introduced:
  - `app.agent.gateway` → `app.mcp.server`
  - `app.agent.nodes.load_and_sniff` → `app.services.context_loader`

## 4. Single Sources of Truth

| Concern | Canonical Location |
|---|---|
| Settings | `backend/app/core/config.py` |
| Error codes & `AppError` | `backend/app/core/errors.py` (see `DEV-01`) |
| Constants & vocabularies | `backend/app/core/constants.py` |
| Clock (only place calling `datetime.now`) | `backend/app/core/clock.py` |
| Caller identity | `backend/app/core/context.py` (`CallerContext` + `ContextVar`) |
| Bearer verification | `backend/app/services/token_service.py` (`TokenService`) |
| Account and profile operations | `backend/app/services/auth.py`, `backend/app/services/profile.py` |
| Catalogue and delivery | `backend/app/services/catalogue.py`, `backend/app/policies/eligibility.py`, `backend/app/policies/eta.py` |
| Cart and checkout | `backend/app/services/cart.py`, `backend/app/services/confirmation.py`, `backend/app/services/orders.py` |
| Order lifecycle | `backend/app/policies/lifecycle.py`, `backend/app/services/simulator.py` |
| Shared Pydantic contracts | `backend/app/schemas/` |
| Business policies (Phase 3+) | `backend/app/policies/` |
| MCP registry and transports | `backend/app/mcp/registry.py`, `server.py`, `auth.py`, `gateway.py` |
| Agent state (Phase 6+) | `backend/app/agent/state.py` |
| Database DDL (Phase 1+) | `backend/app/models/` + Alembic migrations |
| Checkpoint lifecycle | `backend/app/agent/checkpointer.py` |
| Dataset import | `backend/app/seed/` |

## 5. Key Operational Constraints

- **Free-tier only:** Render free web service (750 h/mo, 15-min idle sleep) + Neon Free PostgreSQL (100 CU-h/mo, 5-min scale-to-zero). No Redis, Celery, message queues, or microservices.
- **`/healthz` touches no database** so uptime pings never burn Neon compute. The specified `/readyz` dependency check remains pending.
- **Single Uvicorn worker** (`--workers 1`) for in-memory rate limiter and SSE fan-out consistency.
- **Zero secrets in repo** — all keys and peppers come from environment variables; logs scrub `tg_`, `cnf_`, bearer tokens, and password fields.
- The application requires a random `TOKEN_PEPPER` of at least 32 bytes at startup. Rotating it invalidates existing tokens.

The public MCP endpoint uses stateless Streamable HTTP and the shared bearer
verifier. The SDK handles the protected-resource metadata and the server checks
Host and Origin against configured values. The private in-process SDK client
receives a trusted caller per invocation. The registry fallback shares its
validation, service adapters, and audit writes.

## 6. Authenticated group carts

The existing group invite accepts an optional verified bearer. The creator is
the leader, and the unique group and user pair represents one membership.
Signed-in members read their groups at `GET /api/groups` and subscribe to
`/api/groups/{group_id}/shared-cart/events`. The shared cart exposes display
names and selections to active members. The public invite stream exposes only
the limited group summary.

Member writes use `POST /api/groups/{group_id}/items`. The service resolves the
owner from the bearer and serializes writes with the group-row lock. It checks
the expected cart version and records the successful operation ID in the same
transaction as the item change. The single-worker API signals connected readers
after commit. The stream checks PostgreSQL every two seconds as a fallback for
changes made through private MCP and sends the latest snapshot on reconnect.
