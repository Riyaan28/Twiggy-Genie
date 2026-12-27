# Twiggy Genie — Architecture

This document describes the **implemented repository**, not every target in the source specification. The application source is authoritative for runtime behavior; the [SRS](docs/Twiggy_Genie_W5_Complete_SRS.md) describes requirements, while [progress](docs/progress.md) and [deviations](docs/deviations.md) record implementation evidence and known gaps. The top-level [README](README.md) is the onboarding guide.

## 1. System overview

Twiggy Genie is a layered, single-deployment application:

- A React/TypeScript single-page application is built by Vite and served as static files by FastAPI in the container.
- FastAPI exposes authenticated REST APIs, server-sent event (SSE) streams, health routes, and a public Streamable HTTP MCP server.
- A LangGraph workflow runs conversational Genie turns and calls a private in-process MCP server.
- Public MCP, private Genie MCP, and REST adapters converge on the same service operations and domain policies.
- PostgreSQL stores the catalogue, identity, commerce, group, conversation, audit, preference, evaluation, and checkpoint state.
- Outbound calls are made to configured LLM providers and, for contextual suggestions, Open-Meteo.

There is no separate worker, message broker, cache server, payment provider, or live restaurant integration. Some coordination and rate limiting are process-local, so the configured single Uvicorn worker is an architectural constraint rather than a throughput recommendation.

### 1.1 Design principles and authority

| Concern | Owner | Boundary |
| --- | --- | --- |
| Interpret a customer utterance and optionally phrase a reply | `LlmRouter` calls from `understand` and `respond` | Model output is validated and cannot directly invoke tools or approve an order. |
| Decide which agent node runs next | LangGraph graph and code-owned edges | Branches, clarification, approval, recovery, and placement are controlled by code. |
| Decide whether a catalogue item or operation is allowed | Backend services, policies, and database constraints | Rechecked on cart changes, preview, and placement; prompts are not enforcement. |
| Persist user, cart, order, group, and conversation state | PostgreSQL | Reads and writes are scoped by verified caller identity where the data is user-owned. |
| Present information and collect customer actions | React SPA | UI state is not trusted as a source of price, eligibility, ownership, or approval. |

The backend is organized around adapters, services, persistence, and pure policy code. `backend/pyproject.toml` configures import-linter contracts for the primary layer boundaries. It is not a microservice architecture: these modules execute in one FastAPI process.

### 1.2 Technology and component responsibilities

| Component | Implementation | Responsibility and communication |
| --- | --- | --- |
| Browser UI | React 19, TypeScript, React Router, Vite | Calls JSON APIs with bearer tokens; uses streamed `fetch` for authenticated SSE and renders server-returned facts. |
| REST/SSE application | FastAPI, Pydantic, Uvicorn | Validates HTTP input, resolves caller context, constructs services, maps errors, and serves SSE/static assets. |
| Conversation orchestration | LangGraph, LangChain Core | Runs the fixed eight-node graph; persists graph checkpoints to PostgreSQL; calls the LLM boundary and tool gateway. |
| Tool transport | Official Python MCP SDK | Serves eight authenticated public tools at `/mcp`; provides an in-process client/server path for Genie. |
| Business layer | `backend/app/services/` and `backend/app/policies/` | Applies catalogue, eligibility, cart, confirmation, order, group, preference, and suggestion rules. |
| Data layer | SQLAlchemy async, psycopg 3, PostgreSQL | Persists domain state through explicit transactions and migrations. |
| External model API | `LlmRouter` with Gemini, Groq, OpenRouter | Tries configured providers in `LLM_PROVIDER_ORDER`; returns a complete response to the graph. |
| Contextual weather | Open-Meteo through `httpx` | Best-effort input to suggestion ranking; response values are cached in PostgreSQL. |
| Build and hosting | Multi-stage Docker, Docker Compose, Render blueprint | Builds SPA assets and Python runtime into one image; Render/Neon deployment is configured but not yet verified live. |

### 1.3 High-level system architecture

```mermaid
flowchart LR
  subgraph Clients
    Browser[Customer browser]
    External[MCP client]
  end
  subgraph App["One FastAPI process"]
    Static[Built React SPA]
    REST[REST and SSE routers]
    PublicMCP[Public MCP at /mcp]
    Graph[LangGraph Genie]
    PrivateMCP[Private in-process MCP server]
    Registry[Shared tool registry]
    Services[Services and policies]
  end
  DB[(PostgreSQL)]
  Saver[(LangGraph checkpoint tables)]
  Providers[Configured LLM providers]
  Weather[Open-Meteo]

  Browser --> Static
  Browser -->|Bearer REST and SSE| REST
  External -->|Streamable HTTP and bearer| PublicMCP
  REST --> Graph
  REST --> Services
  Graph -->|In-memory MCP client| PrivateMCP
  PublicMCP --> Registry
  PrivateMCP --> Registry
  Registry --> Services
  Services --> DB
  Graph --> Saver
  Graph --> Providers
  Services -->|Suggestions only| Weather
```

The private MCP server is not mounted at an HTTP path. The public server and Genie server expose different tool sets from the same registry. The diagram shows the configured architecture; it does not imply that a production Render deployment is currently running.

## 2. Request paths and backend organization

### 2.1 Browser-to-backend communication

```mermaid
sequenceDiagram
  autonumber
  participant User
  participant SPA as React SPA
  participant API as FastAPI router
  participant Auth as TokenService
  participant Service as Domain service
  participant DB as PostgreSQL

  User->>SPA: Navigate, search, edit cart, or submit
  SPA->>API: JSON request with Authorization: Bearer
  API->>Auth: Verify token and scope
  Auth->>DB: Look up token hash and expiry/revocation
  DB-->>Auth: Token row / no match
  Auth-->>API: CallerContext
  API->>Service: Validated request plus caller
  Service->>DB: Scoped reads / transaction writes
  DB-->>Service: Current domain state
  Service-->>API: Typed result or AppError
  API-->>SPA: JSON response and X-Request-ID
  SPA-->>User: Render server result
```

For a streamed endpoint, the router returns `text/event-stream`. The SPA uses `fetch` and parses events where an `Authorization` header is required; the public invite stream can use the invite token in its URL. Streams check disconnects and enforce per-user stream limits. They are finite-duration streams with reconnection/snapshot behavior rather than a WebSocket connection.

### 2.2 API organization

Routers live under `backend/app/api/routers/`; `backend/app/main.py` registers them and wires runtime dependencies.

| Router | Implemented surface |
| --- | --- |
| `auth.py` | `POST /api/auth/signup`, `/login`, `/logout` |
| `me.py` | `/api/me`, profile read/update, personal token creation/list/revocation, preference clear |
| `public.py` | Public city catalogue |
| `catalogue.py` | Restaurant search/detail/menu and cross-restaurant dish search |
| `suggestions.py` | Authenticated contextual suggestions |
| `commerce.py` | Cart read/write/validation, preview, order place/history/detail/cancel, order SSE |
| `conversations.py` | Genie conversation create/read/history and turn SSE |
| `groups.py` | Account group lifecycle, public invite join/menu/items/status stream, authenticated shared-cart stream |
| `eval.py` | Optional evaluation-token endpoint |
| `health.py` | `/healthz` liveness and `/readyz` database query |
| `testhooks.py` | Test-only mutation hooks, included only when enabled outside production |

`/docs`, `/redoc`, and `/openapi.json` depend on `ENABLE_DOCS`/environment defaults. OpenAPI generates `frontend/src/types/types.gen.ts`; `scripts/gen_types.sh` regenerates and checks the file.

### 2.3 Backend modules and data access

| Path | Role |
| --- | --- |
| `backend/app/api/` | HTTP adapters and dependency injection. `CallerDep` verifies bearer credentials and creates a request-scoped `CallerContext`. |
| `backend/app/agent/` | Typed Genie state, graph, edges, nodes, prompts, deterministic interpretation helpers, LLM router, and checkpoint lifecycle. |
| `backend/app/mcp/` | Token verification adapter, SDK servers, typed tool registry, tool adapters, error conversion, and in-memory gateway. |
| `backend/app/services/` | Domain operations and business transactions, including auth, catalogue, cart, confirmation, order, group, conversation, and suggestions. |
| `backend/app/policies/` | Reusable deterministic rules for eligibility, ETA, order lifecycle, and recommendation ranking. |
| `backend/app/repositories/` | Caller-aware query helpers used by service operations. Some services also issue SQLAlchemy queries directly; repository modules are not the only SQL path. |
| `backend/app/models/` | SQLAlchemy models and PostgreSQL constraints/indexes. |
| `backend/app/schemas/` | Pydantic contracts shared across HTTP and MCP adapters. |
| `backend/app/db/` | Async engine/session creation and `UnitOfWork` transaction wrapper. |
| `backend/app/middleware/` | Request IDs, body-size limits, security headers, and exception-to-safe-error mapping. |
| `backend/app/seed/` | Validates source data and performs an idempotent database seed. |
| `backend/app/evaluation/` | Fixtures, independent oracle, fake/replay/live runner, and hidden simulation. |

`UnitOfWork` starts one async SQLAlchemy transaction and commits on normal exit or rolls back when an exception escapes. Identity, catalogue, cart, order, group, confirmation, and audit operations use the shared PostgreSQL database. Alembic owns application schema changes. The LangGraph Postgres saver creates and manages its checkpoint tables separately during app lifespan startup.

## 3. Database model

The database is PostgreSQL-specific. Dataset IDs for restaurants and dishes are preserved; account-owned and transactional records use UUIDs. Money is represented as integer rupees. The seed validates the JSON/CSV sources before upserting rows and records dataset checksums.

```mermaid
erDiagram
  USERS ||--|| USER_PROFILES : has
  USERS ||--o{ USER_ALLERGENS : declares
  USERS ||--o{ API_TOKENS : owns
  USERS ||--o{ USER_PREFERENCES : learns
  USERS ||--o{ CARTS : owns
  USERS ||--o{ ORDERS : places
  USERS ||--o{ ORDER_CONFIRMATIONS : authorizes
  USERS ||--o{ CONVERSATIONS : owns
  USERS ||--o{ GROUP_ORDERS : hosts
  USERS o|--o{ GROUP_PARTICIPANTS : joins
  USERS o|--o{ TOOL_AUDIT : generates
  RESTAURANTS ||--o{ DISHES : serves
  RESTAURANTS o|--o{ CARTS : selected_for
  RESTAURANTS ||--o{ ORDERS : fulfills
  RESTAURANTS ||--o{ GROUP_ORDERS : selected_for
  DISHES ||--o{ DISH_ALLERGENS : tagged_with
  DISHES ||--o{ CART_ITEMS : selected
  DISHES ||--o{ GROUP_ITEMS : selected
  DISHES ||--o{ ORDER_ITEMS : snapshotted
  CARTS ||--o{ CART_ITEMS : contains
  CARTS o|--o{ ORDER_CONFIRMATIONS : previewed
  GROUP_ORDERS ||--o{ GROUP_PARTICIPANTS : contains
  GROUP_ORDERS ||--o{ GROUP_ITEMS : contains
  GROUP_ORDERS o|--o{ ORDER_CONFIRMATIONS : previewed
  GROUP_PARTICIPANTS ||--o{ GROUP_ITEMS : owns
  GROUP_PARTICIPANTS o|--o{ GROUP_ITEM_MUTATIONS : deduplicates
  GROUP_PARTICIPANTS o|--o{ ORDER_ITEMS : attributed_to
  ORDER_CONFIRMATIONS ||--o| ORDERS : consumed_into
  GROUP_ORDERS o|--o| ORDERS : places
  ORDERS ||--o{ ORDER_ITEMS : snapshots
  ORDERS ||--o{ ORDER_EVENTS : records
  CONVERSATIONS ||--o{ MESSAGES : contains
  CONVERSATIONS o|--o{ TOOL_AUDIT : traces
  EVALUATION_RUNS ||--o{ EVALUATION_RESULTS : contains
```

**Legend:** `||` means exactly one; `o{` means zero or many; `o|` means zero or one. `order_confirmations` points to either one cart or one group, enforced by a database check. An `order` references one consumed confirmation. `weather_cache` and `dataset_meta` are standalone keyed tables. LangGraph checkpoint tables are library-managed and are not SQLAlchemy domain models.

Important aggregate tables:

| Aggregate | Tables | Notes |
| --- | --- | --- |
| Identity | `users`, `user_profiles`, `user_allergens`, `api_tokens` | Password hash, profile, normalized allergen rows, and hashed opaque tokens. |
| Catalogue | `dataset_meta`, `restaurants`, `dishes`, `dish_allergens` | Seeded competition data; catalogue writes are not customer features. |
| Individual commerce | `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `order_events` | Versioned cart, confirmation snapshot, immutable order lines, and event history. |
| Group commerce | `group_orders`, `group_participants`, `group_items`, `group_item_mutations` | Invite and participant secrets are hashed; mutation receipts support retry safety. |
| Agent | `conversations`, `messages`, `tool_audit`, `user_preferences` | Durable chat, trace/audit, and preference signals. |
| Evaluation/context | `evaluation_runs`, `evaluation_results`, `weather_cache` | Optional stored evaluation and cached city weather. |

## 4. Authentication and authorization

REST and public MCP use opaque bearer tokens. Signup/login use Argon2id password hashing; the token service stores an HMAC-SHA256 digest keyed by `TOKEN_PEPPER`, and checks token kind, scope, expiry, and revocation. The raw bearer token is returned only on issuance. The implementation does not use JWTs or provide OAuth login.

```mermaid
sequenceDiagram
  autonumber
  participant Client as Browser or MCP client
  participant Adapter as REST dependency or MCP verifier
  participant Token as TokenService
  participant DB as PostgreSQL
  participant Service as Domain service
  participant Repo as Scoped query

  Client->>Adapter: Authorization: Bearer token
  Adapter->>Token: Verify token and required scope
  Token->>DB: Lookup HMAC token hash
  DB-->>Token: Kind, scopes, expiry, revocation
  alt Invalid, expired, revoked, or missing scope
    Token-->>Adapter: Authentication/authorization error
    Adapter-->>Client: Safe error response
  else Valid
    Token-->>Adapter: CallerContext(user_id, token_id, kind, scopes)
    Adapter->>Service: Call with CallerContext
    Service->>Repo: Query owned resource
    Repo->>DB: Filter by caller identity
    DB-->>Repo: Owned rows only
    Repo-->>Service: Domain state
    Service-->>Client: Result
  end
```

Ownership is enforced in service/query paths, not by a client-supplied `user_id`. Foreign resources are generally reported as not found to avoid disclosing their existence. Public MCP additionally requires the `mcp` scope and SDK transport checks for configured hosts/origins. Group invite routes are a separate capability boundary: possession of the high-entropy invite token permits only the documented group operations, and participant secrets protect guest writes.

## 5. Individual ordering architecture

```mermaid
sequenceDiagram
  autonumber
  participant Customer
  participant SPA as React SPA or Genie
  participant API as REST router or MCP registry
  participant Cart as CartService and eligibility policy
  participant Confirm as ConfirmationService
  participant Order as OrderService
  participant DB as PostgreSQL

  Customer->>SPA: Select dish / request food
  SPA->>API: Add or set cart line
  API->>Cart: Validate caller, dish, quantity, restaurant, restrictions
  Cart->>DB: Lock/update cart and cart_items; increment version
  DB-->>Cart: Committed cart
  Cart-->>SPA: Cart view
  Customer->>SPA: Request preview
  SPA->>API: POST /api/orders/preview (or preview_order tool)
  API->>Confirm: Recheck current cart and eligibility
  Confirm->>DB: Persist expiring confirmation bound to cart version and snapshot hash
  DB-->>Confirm: Confirmation record
  Confirm-->>SPA: Preview and confirmation_id
  SPA-->>Customer: Show price, items, ETA, warnings
  Customer->>SPA: Explicit approval (+ high-value acknowledgement when required)
  SPA->>API: Place using confirmation_id
  API->>Order: Atomically claim confirmation
  Order->>DB: Lock owner/cart; revalidate snapshot; consume confirmation; create order/items/event
  DB-->>Order: Transaction committed
  Order-->>SPA: Order view
  SPA-->>Customer: Tracking page
```

### 5.1 Catalogue and safety decisions

`CatalogService` applies search filters and computes caller-specific eligibility. `app/policies/eligibility.py` checks:

- declared and additive session allergens against dish tags;
- whether allergen metadata is known when the caller has allergen restrictions;
- diet and Jain-friendly flags;
- restaurant `is_open` and, when strict opening-hour enforcement is active, listed opening hours;
- dish price/availability constraints.

The same policy is applied again by service operations rather than trusting a prior UI or model result. ETA uses preparation time and travel estimation based on the saved delivery location or a city-centroid fallback. No external geocoder is part of the runtime. Unknown real-world cross-contamination or inaccurate source tags cannot be ruled out by this system.

### 5.2 Confirmation and order lifecycle

Preview creates a server-side confirmation whose digest is bound to the user, cart/group version, total, and snapshot. The plain confirmation is returned to a REST checkout client; Genie keeps it in graph state and does not put it in generated customer-facing text. Placement checks expiry, single use, current version/snapshot, and current policy results within a transaction. An order over `HIGH_VALUE_THRESHOLD` requires a separate acknowledgement.

Order status is not driven by a scheduled task. `OrderService` stores a schedule at placement; tracking/history/SSE reads call `advance_if_due`, which applies due transitions with conditional updates and appends `order_events`. The user may cancel only during `PLACED` or `ACCEPTED`. No payment or delivery side effect occurs.

```mermaid
stateDiagram-v2
  [*] --> PLACED: confirmed placement
  PLACED --> ACCEPTED: stored deadline reached
  ACCEPTED --> PREPARING: stored deadline reached
  PREPARING --> OUT_FOR_DELIVERY: stored deadline reached
  OUT_FOR_DELIVERY --> DELIVERED: stored deadline reached
  PLACED --> CANCELLED: owner cancels
  ACCEPTED --> CANCELLED: owner cancels
  DELIVERED --> [*]
  CANCELLED --> [*]
```

Each order's stored schedule uses `SIM_TIME_SCALE`; a configuration change does not rewrite already-created order schedules. `OrderEvent` rows provide durable history and SSE replay identifiers.

## 6. Group ordering

Groups are single-restaurant orders with a host/leader and participant-owned lines. Account membership and invite participants use different authorization paths. On group creation, the raw invite token is returned once while its hash is stored. A guest join similarly receives a participant secret once; only its hash is stored. Authenticated members are tied to an account and can list their groups.

```mermaid
sequenceDiagram
  autonumber
  participant Host
  participant Guest
  participant UI as GroupOrdering UI
  participant API as groups router
  participant Group as GroupService
  participant Policy as Eligibility policy
  participant DB as PostgreSQL

  Host->>UI: Choose restaurant and start group
  UI->>API: POST /api/groups with bearer token
  API->>Group: Create group for verified host
  Group->>DB: Store group, host participant, invite-token hash
  DB-->>Group: Group ID and expiry
  Group-->>UI: Group ID and one-time join_url
  Host-->>Guest: Share invite link
  Guest->>API: POST /api/g/{token}/join (optional account bearer)
  API->>Group: Validate invite, status, capacity, membership
  Group->>DB: Store participant and participant-secret hash
  DB-->>Guest: Participant credentials / account membership
  Guest->>API: Add or set own group items
  API->>Group: Resolve participant and current menu item
  Group->>Policy: Check this participant's diet/allergens
  Policy-->>Group: Eligible or blocked
  Group->>DB: Lock group, enforce version/cap, persist line
  DB-->>Group: Updated group
  Group-->>Guest: Own update result
  Host->>API: Preview group with expected version
  API->>Group: Revalidate all lines and group limits; lock version
  Group->>DB: Issue group-bound confirmation
  Host->>API: Place using confirmation and acknowledgement
  API->>Group: Consume confirmation and create merged order
  Group->>DB: Atomic placement and group/order linkage
  DB-->>Host: Order view
```

### 6.1 Roles and group rules

| Actor | Allowed operations |
| --- | --- |
| Host/leader | Create the group; view participant display names and item totals; remove a non-host participant while the group is open; preview, place, or cancel an eligible active group. |
| Authenticated member | Join by invite, list owned membership, mutate their own lines, read the authenticated shared cart and track the associated order. |
| Guest participant | Join with an invite and use the participant secret for their own lines and the limited public group stream. |

The service fixes the restaurant at group creation, enforces participant and per-person limits, and checks each participant against their own diet/allergens. The host sees a checked/eligible indication rather than another participant's restrictions. Preview uses the expected group version; a write while the group is locked is rejected or reopens the group and supersedes its prior confirmation. The host's delivery profile is used for the merged order.

## 7. Real-time communication

SSE is used for server-to-client updates. There is no WebSocket service or broker. HTTP streams are authenticated where required, poll/read persisted state as a recovery mechanism, support reconnects, and close on terminal state or disconnect.

```mermaid
sequenceDiagram
  autonumber
  participant Member as Authenticated member
  participant Browser
  participant API as Shared-cart SSE router
  participant Group as GroupService
  participant DB as PostgreSQL
  participant Signal as In-process cart signal

  Browser->>API: GET /api/groups/{id}/shared-cart/events with bearer
  API->>Group: Verify group membership
  Group->>DB: Read current group/cart snapshot
  DB-->>Browser: Initial shared_cart event with version
  Member->>API: POST /api/groups/{id}/items with expected_version and operation_id
  API->>Group: Authorize member and validate change
  Group->>DB: Lock group; apply idempotent mutation; increment version; commit
  Group->>Signal: Notify local stream listeners
  Signal-->>API: Wake stream to re-read
  API->>DB: Fetch newest authorized snapshot
  DB-->>Browser: shared_cart event with newer version
  Note over API,DB: Periodic DB reads recover events missed during disconnects
  Browser->>API: Reconnect
  API->>DB: Read current snapshot
  DB-->>Browser: Full latest snapshot replaces missed revisions
```

There are two related group streams:

- `GET /api/groups/{group_id}/shared-cart/events` is authenticated and returns the shared cart to a current account member. It emits versioned snapshots and sends the current full snapshot on every connection; it does not replay historical revisions or use `Last-Event-ID`. Database polling recovers changes that did not signal the current process.
- `GET /api/g/{token}/events` uses the invite token and exposes a limited public status summary, not private dietary details.

Individual order streams use `GET /api/orders/{order_id}/events`; Genie turns use SSE from `POST /api/conversations/{id}/turns`. These streams are separately authorized and have per-user concurrency limits.

## 8. Genie and agentic AI

### 8.1 Implemented graph

`backend/app/agent/graph.py` defines exactly eight nodes. `recover` is a conditional-edge decision function, not a ninth node.

```mermaid
flowchart TD
  Start([START]) --> Load[load_and_sniff]
  Load --> Understand[understand: structured intent]
  Understand --> Route[route: code-owned branch]
  Route -->|small talk, refusal, stray approval| Respond[respond: grounded facts]
  Route -->|action branch| Clarify[clarify_gate: deterministic checks]
  Clarify -->|question required| Respond
  Clarify -->|ready to act| Act[act: validated private tools]
  Act -->|preview ready| Gate[human_gate: interrupt]
  Act -->|result or handled error| Respond
  Gate -->|approve| Place[place: guarded service call]
  Gate -->|decline or expired| Respond
  Gate -->|modify| Understand
  Gate -->|high-value approval still needed| Gate
  Place -->|success or terminal error| Respond
  Place -.->|confirmation stale/expired: re-preview| Act
  Respond --> End([END])
```

**Dashed arrows** represent conditional graph edges, not extra nodes. Recoverable database/MCP failures are retried up to two times inside the `act` or `place` node wrapper; they are not graph edges. Stale/expired confirmations return to action for a new preview. Other policy errors become grounded explanations and alternatives.

| Node | Responsibility |
| --- | --- |
| `load_and_sniff` | Loads trusted profile/cart context, normalizes input, extracts deterministic safety/approval signals, and initializes turn state. |
| `understand` | Calls the configured LLM for a Pydantic `TurnIntent`; validates and overlays deterministic signals such as allergies, quantities, and confirmation words. |
| `route` | Maps intent to a closed, code-owned branch; the model does not select a tool. |
| `clarify_gate` | Applies deterministic slot and ambiguity rules; may ask a single prioritized question. |
| `act` | Resolves references, builds constrained arguments, calls catalogue/cart/order/group tools, and builds structured facts. |
| `human_gate` | Calls LangGraph `interrupt`; only an explicit resume decision can approve or decline. High-value orders require the additional acknowledgement stage. |
| `place` | Calls `place_order` or `place_group_order` only after the gate decision and a stored confirmation. |
| `respond` | Builds a deterministic facts-first fallback; may ask the LLM to phrase constrained option/clarification text, then validates the result. |

### 8.2 State, LLM calls, and SSE

`GenieState` carries typed intent, turn text, profile/cart facts, candidate identifiers, pending question, preview card, gate state, tool/node trace, and recovery information. LangGraph uses a PostgreSQL checkpointer keyed by conversation UUID. Application `conversations` and `messages` rows separately provide ownership, history, and pending-gate metadata. Startup initializes the saver and removes checkpoint threads for conversations whose `updated_at` is older than seven days.

The `LlmRouter` currently supports Gemini, Groq, and OpenRouter HTTP chat-completion endpoints. It tries configured providers in order and fails with `LLM_UNAVAILABLE` after the configured candidates fail. The environment has an `OLLAMA_BASE_URL` setting, but the router does not currently consume it. The model is used for intent interpretation and limited response phrasing; it does not receive a tool executor or confirmation ID as a placement instruction.

The turn endpoint emits events including `progress`, `tool_result`, `preview`, `interrupt`, `token`, `cards`, `error`, `group_invite`, and `done`. The provider call returns a completed text response; the server then emits response text in word-sized `token` events. This is SSE presentation, not provider-native incremental token generation. If voice transcript confidence is low, the server asks for review rather than acting.

## 9. MCP server and tools

### 9.1 Public and private transports

```mermaid
sequenceDiagram
  autonumber
  participant Client as External MCP client
  participant HTTP as /mcp SDK transport
  participant Verify as StaticTokenVerifier
  participant Token as TokenService
  participant Registry as ToolRegistry
  participant Service as Commerce service
  participant DB as PostgreSQL
  participant Graph as Genie graph
  participant Gateway as In-memory MCP gateway

  Client->>HTTP: initialize / tools/list / tools/call
  HTTP->>Verify: Check bearer token and mcp scope
  Verify->>Token: Verify opaque token
  Token->>DB: Verify HMAC hash, expiry, revocation
  DB-->>Token: Token record
  Token-->>HTTP: SDK AccessToken
  HTTP->>Registry: Validate tool name and Pydantic input
  Registry->>Service: Invoke handler with CallerContext
  Service->>DB: Caller-scoped operation
  DB-->>Service: Domain result
  Service-->>Registry: Typed Pydantic output
  Registry-->>Client: structuredContent and text result
  Graph->>Gateway: Call private Genie tool
  Gateway->>Registry: Same validation and handler path
```

The public SDK application uses stateless Streamable HTTP at `/mcp`, protected-resource metadata, required `mcp` scope, and Host/Origin checks. Tokens are pre-issued session, personal, or evaluation credentials; there is no OAuth authorization server or OAuth login endpoint. The additional `/.well-known/oauth-protected-resource/mcp` route is a metadata alias, not an OAuth token endpoint.

The private path constructs an SDK server and an in-memory client during FastAPI lifespan startup. If SDK client initialization fails, `RegistryGateway` invokes the same registry directly and logs degraded startup. Neither the private MCP server nor its tools are reachable as an HTTP endpoint.

### 9.2 Tool registry

Each `ToolSpec` contains an input Pydantic model, output Pydantic model, service handler, public/private visibility, and operation annotations. The registry validates input and output, checks MCP scope/rate limits for public calls, maps domain errors to MCP tool errors, and writes audit outcomes without logging raw inputs or confirmation tokens.

| Visibility | Tool names |
| --- | --- |
| Public at `/mcp` (8) | `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` |
| Private to Genie (7) | `replace_cart_item`, `get_recommendations`, `get_usual_orders`, `create_group_order`, `get_group_summary`, `preview_group_order`, `place_group_order` |

The public API and MCP share service operations. MCP Inspector verification notes and a manual checklist are in [`docs/mcp-inspector.md`](docs/mcp-inspector.md); compatibility with every third-party MCP host is not claimed.

## 10. Frontend architecture

`frontend/src/App.tsx` composes the signed-in workspace and route table. It uses React Router, React hooks, generated OpenAPI types, and a small `services/api.ts` helper that adds bearer headers and maps error responses. There is no backend state or business policy in the browser.

| UI module | Responsibility |
| --- | --- |
| `components/AuthScreen.tsx`, `AppHeader.tsx` | Authentication entry, navigation, theme and sign-out actions. |
| `components/HomePage.tsx`, `Discovery.tsx` | Landing, restaurant search, menu display, and create-group entry. |
| `Shopping.tsx`, `components/Preferences.tsx` | Cart, checkout preview/confirmation, and profile preferences. |
| `components/GroupOrdering.tsx` | Invite join, group membership, leader shared cart, participant edits, and group checkout. |
| `components/OrdersPage.tsx`, `Screens.tsx` | Order list/detail and settings/evaluation screens. |
| `components/GeniePresentation.tsx`, `App.tsx` | Genie conversation view, cards, approval UI, and SSE request handling. |
| `components/LiveTiming.tsx` | Visibility-aware order timing/polling display. |
| `styles/` and `assets/` | CSS and local visual assets. |
| `types/types.gen.ts` | Generated types from backend OpenAPI, checked in CI. |

The SPA keeps the signed-in token in `sessionStorage`; transient input, message, cart, group, and pending UI state is managed with component state and browser storage where appropriate. Authenticated streams use `fetch` so the bearer header can be set. The anonymous group guest flow uses the invite capability and participant secret.

## 11. Infrastructure, configuration, and operations

### 11.1 Local and configured deployment

```mermaid
flowchart LR
  Dev[Developer workstation] --> Compose[Docker Compose]
  Compose --> LocalApp[App image: SPA plus FastAPI]
  Compose --> LocalDB[(PostgreSQL 16)]
  CI[GitHub Actions] -->|tests and audits| Repo[GitHub repository]
  Repo -. configured auto-deploy .-> Render[Render Docker web service]
  Browser[Browser and MCP clients] -->|HTTPS| Render
  Render -->|one Uvicorn worker| Runtime[Python runtime and static SPA]
  Runtime -->|TLS DATABASE_URL| Neon[(External PostgreSQL / Neon)]
  Runtime --> Providers[Configured LLM APIs]
  Runtime --> Weather[Open-Meteo]
```

The deployment topology above is the repository configuration, not proof of an active hosted deployment.

- `Dockerfile` builds the frontend with Node 22, copies its output into the Python 3.13 runtime, and runs as a non-root `appuser`.
- `docker-compose.yml` provides PostgreSQL 16 and the app for local development. Compose credentials are local development defaults, not production secrets.
- `deployment/start.sh` runs `alembic upgrade head`, applies the selected seed behavior, then starts `uvicorn` with `--workers 1`.
- `render.yaml` configures a Render Docker web service and environment placeholders. `docs/deployment.md` describes Neon/Render setup. Production deployment and cold-start measurement are not recorded as complete.
- `/healthz` is database-free. `/readyz` issues `SELECT 1` and returns `ready` or `degraded`; it does not expose connection details.
- CI runs backend checks against PostgreSQL 16, frontend type/lint/test/build steps, generated type verification, dependency audits, and the credential-format scan.

### 11.2 Environment configuration

`backend/app/core/config.py` is the settings source. Main operational values are:

| Area | Settings |
| --- | --- |
| Runtime/database | `APP_ENV`, `DATABASE_URL`, `TOKEN_PEPPER`, `ALLOWED_ORIGINS`, `PUBLIC_BASE_URL`, `RENDER_EXTERNAL_HOSTNAME`, `ENABLE_DOCS` |
| Models | `LLM_PROVIDER_ORDER`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `LLM_MODEL_*`, `LLM_TIMEOUT`, `LLM_MAX_TURN_SECONDS` |
| Commerce | `CONFIRMATION_TTL_SECONDS`, `HIGH_VALUE_THRESHOLD`, `MAX_QTY_PER_LINE`, `STRICT_OPEN_HOURS`, `CANCEL_WINDOW_SECONDS`, `SIM_TIME_SCALE` |
| Data/evaluation | `DATASET_DIR`, `SEED_ON_START`, `EVAL_TOKEN_ENABLED`, `EVAL_USER_CAP` |
| Operations | `ENABLE_TEST_HOOKS`, `TEST_HOOK_KEY`, `LOG_LEVEL` |

The complete checked-in sample is [`.env.example`](.env.example). Do not commit local credentials. Production startup rejects a missing/placeholder token pepper and rejects test hooks. `OLLAMA_BASE_URL`, `VOICE_SERVER_STT`, `WEATHER_ENABLED`, and `WEATHER_CACHE_MINUTES` are defined but not currently read by their respective runtime implementations.

## 12. Security and reliability properties

| Risk | Implemented control |
| --- | --- |
| Forged or stale identity | Opaque bearer verification against stored token hashes, expiry, revocation, and scopes; caller identity is not accepted from request data. |
| Cross-user data access | Service and query paths take `CallerContext` and scope owned operations; tests cover cross-user access. There is no claim of PostgreSQL row-level security. |
| Unsafe input or unexpected fields | Pydantic request/tool schemas validate lengths, formats, enums, numeric bounds, and unknown fields. Database constraints provide an additional invariant layer. |
| Allergy/diet/availability mismatch | Shared eligibility policy; additive caller restrictions; repeated checks at writes, preview, and placement. Allergen metadata quality and cross-contamination remain external limitations. |
| Prompt or catalogue injection | Catalogue descriptions and user messages are treated as untrusted data; action selection is code-owned; tool calls are constructed from validated fields and rechecked by services. |
| Accidental/unapproved purchase | Preview is separate from placement; confirmation is random, hashed, expiring, one-use and snapshot-bound; high-value acknowledgement is a separate gate. |
| Duplicate or racing operations | PostgreSQL transactions, row locks/conditional updates, version checks, unique constraints, and group operation receipts. |
| Lost stream updates | Persisted order events and snapshots/reconnect for streams; shared-cart clients receive current snapshots and can recover through database reads. |
| LLM/API outage | Provider fallback chain, bounded graph recovery, deterministic response fallbacks; commerce validation does not depend on model output. |
| HTTP misuse | Body-size limit, CORS allowlist, security headers, request IDs, rate limits, safe exception responses, and public MCP Host/Origin validation. |

### 12.1 Process-local constraints

The rate limiter, stream count, and local group-cart notification signal are in process memory. Group streams also reread PostgreSQL to recover missed notifications, but this does not make multi-worker coordination complete. Keep one Uvicorn worker as configured. Horizontal scaling requires shared rate limiting and cross-process event coordination or a deliberate replacement design.

No background task advances orders. The simulator persists transitions on reads/SSE ticks. There are no durable job queues or email/push notifications.

## 13. Implementation status and gaps

Implemented core paths include authentication/profile, catalogue and eligibility, cart/confirmation/order lifecycle, eight public MCP tools, the LangGraph conversation flow, authenticated group checkout/shared-cart streams, contextual suggestions, and the evaluation harness. The phase record in `docs/progress.md` contains test evidence; it should be consulted for the exact run/environment, rather than extrapolating a local result to production.

Items to treat as incomplete or environment-dependent:

- Render/Neon production deployment and cold-start observations are pending in the progress record.
- The checked-in evaluation result is fake-mode `core25`; a live provider-backed `core25` and `all40` run has not been recorded.
- Live LLM behavior depends on provider credentials and model IDs; a configured provider bake-off is not checked into this repository.
- `OLLAMA_BASE_URL` is not consumed by the current LLM router.
- Server-side speech transcription is not implemented; `VOICE_SERVER_STT` is only a setting. Browser speech APIs are environment-dependent.
- Weather-related settings for enablement/cache duration are not consumed; suggestions currently call Open-Meteo with a fixed 30-minute cache and fall back if unavailable.
- The stored SRS progress notes identify a remaining one-to-one security/prompt-injection test traceability gap (DEV-23). Use the current deviation/progress records before treating SRS acceptance as complete.
- Third-party MCP host compatibility beyond the checked Inspector/Python SDK paths is not guaranteed.
- No real payment, courier, geocoding, restaurant integration, or production fulfillment is implemented.

`diagrams/*.mmd` and parts of the SRS contain design-time diagrams. In particular, a diagram may label the private Genie tool server as `/genie-mcp`; current code keeps it in-process, as documented in `docs/deviations.md` (DEV-10). The implementation diagrams in this document describe the current code paths.
