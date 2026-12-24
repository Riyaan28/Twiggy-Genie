# Twiggy Genie — Progress Log

Tracking phase-by-phase implementation per SRS Chapters 45 and 47.10.

## Phase 8 — Guardrails and security sweep · 2026-12-24

Started the SRS Chapter 24 and Phase 8 sweep. Added secret-scrubber checks,
safe-error and security-header checks, and rate-limit expiry tests. The CI
failure from Phase 7 was fixed before this phase began. Ruff, mypy, and the
security tests pass locally.

### Phase 8 review and CI evidence · 2026-12-24

GitHub Actions run [51618483652](https://github.com/Riyaan28/Twiggy-Genie/actions/runs/51618483652)
completed successfully. The backend job provisioned PostgreSQL, applied the
migrations, seeded the competition data, ran the full pytest suite with
coverage, and verified generated OpenAPI types. Ruff, formatting, mypy,
import-linter, and the database-backed tests all passed. The frontend job
passed npm installation, TypeScript, ESLint, Vitest, and the production build.
The audit job passed pip-audit, npm audit at the high threshold, and the
credential-format scan.

Phase 8 requirements evidenced by the current implementation and CI are
FR-SEC-004, FR-SEC-006, FR-SEC-007, BR-01, BR-02, BR-13, BR-29, and the
security-header, request-size, rate-limit, secret-scrubbing, safe-error,
caller-scoped repository, MCP host/origin, audit, and graph-policy checks
already present in the phase and earlier suites. No violation was reported by
the CI run.

The Phase 8 Definition of Done is recorded as **conditional**. The CI run is
green, but a dedicated named matrix for every TC-INJ-001…010 and TC-SEC-001…010
case through REST, MCP, and the graph has not yet been added. The existing
tests cover the implemented controls and the database-backed isolation paths,
but they do not provide one-to-one traceability for all twenty SRS test IDs.
This is DEV-23 and remains a Phase 9 prerequisite. The local Docker engine was
also unavailable during the review; PostgreSQL evidence therefore comes from
the GitHub runner.

### Phase 9 preparation · 2026-12-24

Chapter 39 and 45.11 were reviewed. Phase 9 will add the reproducible
evaluation CLI, oracle, replay cache, hidden-test simulation, result JSON and
`docs/eval/latest.md` generation, plus the `/api/eval/*` run/result surface
where required by the existing schema. The implementation must run `core25`
before `all40`, support `fake`, `replay`, and `live` modes, keep safety
counters at zero, and preserve failures in the generated README table. The
entry checklist is in [`docs/eval/phase9_plan.md`](eval/phase9_plan.md).

## Phase 9 — Evaluation harness and test completion · 2026-12-24

Phase 9 implementation has started. Added the Chapter 39 intent fixture set,
independent summary oracle, deterministic fake/replay runner, result JSON and
Markdown generation, README result markers, and the 15-task hidden simulation.
The CLI supports `core25`, `all40`, explicit IDs, `fake`, `replay`, `live`, and
the `--hidden` simulation command. TC-EVAL-001…006 contract tests are included.

- Verified locally with compile checks and a smoke run: `core25` reports 25
  intents and the hidden simulation reports 15/15 with zero safety violations.
- The local backend test environment is missing the pinned LangGraph package,
  so normal pytest collection could not run locally. CI remains required for
  the full suite.
- Phase 9 is **in progress**. Live REST/MCP driving, database persistence into
  `evaluation_runs` and `evaluation_results`, and a verified `all40` run remain.

The live REST/SSE adapter and optional database persistence are now implemented.
`--base-url` selects the public service and `--persist` writes the existing
evaluation tables. Live rows are scored from observed SSE events and retain
the transcript. A live run has not been executed in this environment because
the local service and provider-backed database are not running.

The hidden simulation now also has a raw Streamable HTTP MCP adapter. It uses
only the eight public tools and records search, menu, cart, preview, and place
failures per task. The live MCP run remains environment-dependent.

GitHub Actions run [51623996226](https://github.com/Riyaan28/Twiggy-Genie/actions/runs/51623996226)
passed all backend, frontend, and audit jobs. The Phase 9 implementation and
TC-EVAL-001…006 suite are CI-verified. The Definition of Done is **conditional**
until a configured service produces a real live `core25` and `all40` result;
the fake/replay and MCP adapter paths are verified without inventing live
metrics.

## Phase 10 — Bonus features · 2026-12-24

Phase 10 has started with the roadmap's B4 work. Added pure time-bucket and
weather-class scoring, eligible-only suggestion ranking, Open-Meteo access with
30-minute database caching and silent fallback, and authenticated
`GET /api/suggestions`. The scorer never permits a dish; it only ranks results
that already passed the shared eligibility policy. TC-CTX-001, TC-CTX-002 and
TC-CTX-005 unit coverage is in place. B2 Hinglish, B3 groups and B1 browser
voice remain for the next increments of this phase.

### Phase 10 B2 — Hinglish deterministic layer

Added `app/agent/lexicon.py`, Unicode/NFKC and Devanagari digit normalization,
Hinglish/Hindi language detection, strict approval lexicon handling, the
`language_hint` turn field, reply-style state, localized deterministic
fallbacks, and a facts-first name-preservation check. Added TC-HIN coverage for
Latin Hinglish, Devanagari quantities, strict `haan`, and verbatim names.
Live-model TC-HIN-001 remains conditional on configured provider credentials.

### Phase 10 B3 — Group ordering core

Added hashed invitation and participant secrets, authenticated host creation,
guest joins, participant-scoped eligibility checks, one-restaurant enforcement,
per-person quantity limits, versioned item changes, and a host summary that
exposes only display names and checked badges. TC-GRP contract/privacy coverage
is in place. Group preview, confirmation-backed placement, participant removal,
and group tracking SSE remain before the full B3 acceptance set is complete.

Group preview and confirmation-backed placement are now implemented: preview
uses a version compare-and-set, revalidates every line for its participant,
checks group and per-person caps, and issues a single-use SC-1 confirmation.
Any edit after lock supersedes the confirmation and reopens the group. Order
placement consumes the matching host-owned confirmation atomically, rechecks
eligibility and high-value acknowledgement, and creates an order with the group
and participant line references.

Added host group cancellation and a token-based public `GET /api/g/{token}/events`
SSE stream. The stream reports group/order status, version, expiry and display
names only, and terminates on cancellation, expiry or delivery.

## Phase 11 — Deployment · 2026-12-24

Added the Render blueprint (`render.yaml`), deployment runbook
(`docs/deployment.md`), production environment coverage in `.env.example`, and
`GET /readyz` for database readiness. `/healthz` remains database-free for the
Render liveness probe. Production deployment and Neon cold-start measurement
are still pending because they require the user's Render/Neon accounts and
deployment secrets.

## Phase 6 — LangGraph agent · 2026-12-23

Implemented the frozen eight-node LangGraph topology with typed state,
deterministic sniffing and confirmation grammar, validated intent extraction,
code-owned routing, one-question clarification, gateway-backed action and
placement, a single human interrupt gate, response fallback, and bounded
recovery. The graph contains no free-form tool loop.

- Requirements covered — FR-AGENT-001 through FR-AGENT-008 baseline behavior,
  BR-12, BR-15, BR-23 through BR-25, NFR-PERF-03, and Chapters 16–18.
- Tests — 12 deterministic agent acceptance tests passed. They cover topology,
  route branches, confirmation grammar, allergen and budget sniffing, and
  recovery decisions. Ruff and mypy passed across 109 files.
- Provider status — the live bake-off was not run because no provider keys or
  model IDs are configured. DEV-21 records this explicitly. Provider selection
  and timeout fallback are implemented through `LlmRouter`.
- Pending — conversation REST/SSE endpoints, database message persistence,
- Conversation endpoints are now wired at `POST /api/conversations`, history
  routes, and `POST /api/conversations/{id}/turns` with ownership checks,
  checkpoint thread IDs, SSE message and interrupt events, and persisted user
  and assistant messages. Live provider bake-off results are recorded in
  DEV-22. The remaining interface work is frontend streaming integration and
  full interrupt resume coverage against a running checkpoint database.
- Frontend `/genie` now creates a conversation, sends text or approval decisions,
  parses SSE message and interrupt events, and renders approval controls. The
  frontend build, lint, and three tests pass.
- Chapter 34 event handling now renders `progress`, `tool_call`, `token`,
  `preview`, `interrupt`, and `done` events. Dedicated Cart and Orders pages are
  available. Orders reconnect with exponential backoff when their SSE stream
  drops and display status transitions from the order stream.

## Phase 5 — MCP server · 2026-12-23

- Delivered FR-MCP-001–009 for the public surface. The SDK serves the eight
  tools at `/mcp`, issues a bearer challenge with resource discovery and
  validates Host and Origin. All calls share the existing commerce safeguards.
- The internal SDK server and direct fallback share a registry. The registry
  exposes 13 names privately, including five registrations for later feature
  services (DEV-20). Audit records contain caller identity, tool name and
  outcome without saving raw inputs or confirmation IDs.
- Fifty interleaved private calls preserved two callers' separate carts.
  Twenty scripted calls matched across the SDK HTTP transport, the private
  SDK client and the registry gateway. Forced SDK initialization failure
  selected the direct gateway, and revocation tests passed for eval and
  personal tokens.
- The backend suite passed 56/56. Ruff, mypy and all four import contracts
  passed. The Docker build and the official Inspector 2.5.0 CLI passed tool
  listing, search, add and preview. The Python SDK also initialized, listed
  tools, and searched over real HTTP. Regenerated REST types matched the
  committed file. See `docs/mcp-inspector.md`.
- The Phase 5 public acceptance checks passed. Optional private feature
  activation follows the roadmap. Cursor and Claude Desktop compatibility
  remain unverified.

## Phase 4 — Cart, confirmation, orders and simulator · 2026-12-23

The REST implementation covers FR-CART-001–008, FR-ORDER-001–010, and
FR-LIVE-001. It applies the shared diet and allergen policy at add, preview,
and place. Checkout uses a single-use PostgreSQL claim, revalidates the cart,
and snapshots prices. Order reads and SSE advance persisted events. Test hooks
are opt-in and require bearer authentication and a separate key.

- Main files include `services/cart.py`, `confirmation.py`, `orders.py`,
  `simulator.py`, the commerce repository and routers, the lifecycle policy,
  and generated OpenAPI types. The original dataset and schema are unchanged.
- PostgreSQL and unit tests passed 55/55, including 20 simultaneous placement attempts
  with one success, high-value rollback, price and allergen revalidation,
  owner isolation, lifecycle boundaries, cancellation, SSE replay, test hooks,
  illegal transitions, and rollback after a failure between order insertion and commit.
  Ruff, mypy and all four import contracts passed. The frontend build, lint,
  and two tests passed. A Docker restart smoke test advanced a persisted order
  to ACCEPTED after the app container restarted (TC-SIM-006).
- DEV-16 through DEV-18 record the scale reporting limitation, preview cap
  persistence, delivery invalidation and rejection of client-supplied prices.
- The documented demo and realistic timing schedules pass unit checks. The
  stored integer offsets do not retain every custom scale exactly (DEV-16).

## Phase 3 — Catalogue and eligibility · 2026-12-23

Implemented authenticated restaurant search, detail, menus and dish search.
The shared pure eligibility policy checks allergens, diet, availability and price.
ETA uses Haversine travel time and the profile location or city centroid.
Opening hours are advisory unless strict mode is enabled. Descriptions are
rebuilt from structured fields. Browse and menu pages support filtering and
display eligibility reasons.

- Requirements covered — FR-REST-001–005, FR-MENU-001–003, and the catalogue
  portions of FR-SEC-001/002 and FR-PROFILE-004.
- Files — `policies/eligibility.py`, `policies/eta.py`, catalogue repository,
  service, schemas and router, React browse/menu pages, generated API types.
- Verification — 42 backend tests and 2 frontend tests passed. The independent
  oracle checked all 3,000 dishes across five diet settings and seven allergens.
  PostgreSQL integration covered filters, location fallback, menu safety and
  sanitized descriptions. Ruff, mypy, import-linter, TypeScript and ESLint passed.
  Linux `make lint test` and generated type comparison passed. Docker build,
  authenticated search and SPA deep-link smoke checks passed.
- Pending — TC-ELG-008/009 require the Phase 4 write path and its defence-in-depth
  tests. Cart actions and ordering remain scheduled for Phase 4.
- Deviations — no new specification deviations recorded.
- Commit — Phase 3 implementation and this progress record are pushed together.

## Phase 2 — Authentication and profile · 2026-12-23

**Local Phase 2 checks passed.** Implemented signup, login, logout, session and
personal tokens, evaluation tokens, profile validation, canonical allergen storage,
the shared `TokenService`, request limits and public city counts. The verifier
returns a token-derived `CallerContext` and supports both API and MCP scopes.
The MCP and SSE adapters are scheduled for later phases.

- Requirements — FR-AUTH-001 through 008 and FR-PROFILE-001 through 005 for
  the Phase 2 identity/profile surface. FR-AUTH-007 and FR-SEC-006 have
  additional endpoint coverage scheduled as those features are implemented.
- Tests — 37 backend tests passed, 87% line coverage. PostgreSQL 16 tests cover
  signup/login/revocation, token expiry and limits, profile and token isolation,
  evaluation bounds/capacity/retention, aliases, request limits and scope checks.
  Argon2-cffi 25.1.0 defaults and configured Argon2id were verified as t=3,
  m=65536 KiB, p=4. Unknown-account login verifies a valid dummy hash.
- `make lint test` passed in Linux with Ruff, mypy, four import contracts,
  TypeScript, ESLint, backend tests and one frontend test. `alembic check`
  reported no new upgrade operations. The Docker build and SPA build passed.
  Container smoke checks passed for health, signup, profile, logout and revoked
  token rejection. Generated TypeScript API contracts were refreshed.
- Files — `backend/app/services/{auth,profile,token_service}.py`, identity
  repository, auth schemas and routers, security and rate-limit modules,
  migration `0002_eval_budget`, integration and security tests, generated types,
  README and ARCHITECTURE.md.
- Decisions — DEV-12 records the owner-approved budget migration. DEV-13 records
  the retention conflict and 48-hour purge. DEV-14 records optional profile
  fields. Password deny-list attribution is in `docs/third-party-notices.md`.
- Pending — MCP/SSE end-to-end authentication tests and commerce isolation tests
  require their scheduled phases. Phase 3 remains unstarted.
- GitHub Actions — [Phase 2 CI](https://github.com/Riyaan28/Twiggy-Genie/actions/runs/51386188086)
  passed backend, frontend and audit jobs. GitHub reported Node 20 action
  deprecation warnings for the existing workflow actions.
- Commit — Phase 2 commit on `main` contains this record.

---

## Codex verification — 2026-12-23

The earlier Phase 0 entry below is retained as historical context. Its open items and test results are superseded by this verification. No commit was created during verification. The initial working tree contained untracked implementation files and a deletion of `docs/reference/desktop.ini`. That deletion was preserved.

### Phase 0 — Project skeleton and environment

**Local Definition of Done passed.** The existing FastAPI factory, health route, settings, error catalogue, logging, request IDs, React shell, Docker stages and CI structure were retained. The audit corrected streamed body limits, middleware headers, exception scrubbing, SQLAlchemy's async dependency and generated OpenAPI types. Production rejects known pepper placeholders. It added hashed Python locks, CI database preparation and a credential-format scan.

- Requirements covered here — FR-ENG-001 baseline, NFR-AVAIL-01 and NFR-MAINT-01 baseline. The broader engineering requirement remains subject to later phases.
- `make lint test` passed in an isolated Linux snapshot with Python 3.13, Node 22 and PostgreSQL 16. Ruff, formatting, mypy, TypeScript and ESLint passed. Import-linter kept 4 contracts.
- The forbidden SQLAlchemy import probe failed as expected with 3 contracts kept and 1 broken. The probe was removed.
- Backend tests passed 23/23 with 89% line coverage. Frontend Vitest passed 1/1 and the production build passed.
- Docker Compose built and served `/healthz` and the SPA with HTTP 200. Thirty subsequent health probes passed. An initial probe during startup ended prematurely.
- Python dependency audit found no known vulnerabilities. npm audit reported zero vulnerabilities after the jsdom update. The repository credential-format scan passed.
- Deviations — DEV-01 through DEV-08 describe earlier decisions. DEV-11 records dependency changes. Remote GitHub Actions execution has not been observed.

### Phase 1 — Dataset import and database

**Local Definition of Done passed.** The existing migration, 24 ORM models, seed loader and data tests were reviewed and retained. The audit added strict Pydantic source validation, required-file checks, full source-field comparison, distribution checks and idempotent checkpoint setup during application startup. The engine now uses the specified pool limits and recycling. ORM constraint names and cyclic foreign-key handling were aligned with the migration.

- Requirements completed — FR-DATA-001, FR-DATA-002, FR-DATA-003 and the Phase 1 portion of NFR-INTEG-01.
- TC-DATA-001 through TC-DATA-008 passed against PostgreSQL 16. Two seeds preserved 120 restaurants, 3,000 dishes and 3,133 allergen rows. All eight injected descriptions were flagged. Corrupted input aborted before writes.
- Every stored source field and normalized allergen row was compared with the original data. `alembic check` reported no new upgrade operations. Checkpoint setup passed twice.
- Final backend suite passed 23/23. `make lint test` also passed in the Linux snapshot. The rebuilt application ran its seed successfully inside Docker.
- Deviations — DEV-09 records the 46-versus-47 base-name discrepancy. DEV-10 records the private MCP diagram label. Original dataset files and IDs remain unchanged.
- Pending — Phase 2 authentication and profile. The specified `/readyz` dependency endpoint remains pending because 45.3 specifies no API changes. GitHub Actions has not been run remotely.
- Commit — none created.

---

## Phase 0 — Project Skeleton and Environment

- **Date:** 2026-12-23
- **Status:** Implemented; **partially verified / awaiting owner decisions** (see Open Items below before starting Phase 1)
- **Commit:** Uncommitted working tree changes (awaiting owner approval)

### Repository Audit & Structural Corrections

- Removed misplaced/duplicate empty folders: `backend/app/tests/`, `frontend/app/`, `dataset/`.
- Removed out-of-spec agent node stubs (`backend/app/agent/nodes/{error,meta,state}.py`) to enforce W5's frozen 8-node graph (`DEV-06`).
- Created missing Chapter 8 directories: `backend/migrations/versions/`, `backend/app/agent/llm/`, `backend/tests/{unit,contract,integration,agent,security,data,load,fakes}/`, `frontend/{public,src/{routes,features/*,contexts,types,styles},tests}/`, `docs/{eval,decisions}/`.
- Preserved committed reference assets untouched: `data/twiggy_genie_v1/`, `diagrams/`, `docs/Twiggy_Genie_W5_Complete_SRS.md`, `docs/reference/` (`DEV-02`, `DEV-03`).
- Removed literal trailing `EOF` heredoc artifacts from 19 prior Python stub files, `main.py`, `pyproject.toml`, and `requirements*.txt`.
- Replaced old/incomplete `requirements*.txt` with exact SRS Chapter 9.1 pinned versions (`DEV-04`).
- Added missing `.gitignore`, `README.md`, `ARCHITECTURE.md`, `docs/deviations.md`, and `docs/progress.md`.

### Requirement IDs Addressed (Phase 0 baseline)

- **FR-ENG-001** (baseline: repo layout, `.env.example`, `README.md`, `ARCHITECTURE.md`, CI workflow, lint/type/import-linter config)
- **NFR-AVAIL-01** (`GET /healthz` makes no database calls — `TC-NFR-002`)
- **NFR-MAINT-01** (`import-linter` contracts configured and negative-tested)
- **TC-NFR-003** (docs and `.env.example` completeness test passing)
- **TC-NFR-004** (backend lint/types/import-linter passing; frontend `eslint` blocked by `DEV-08`)
- **TC-NFR-006** (baseline: all `ErrorCode` values registered in `ERROR_CATALOGUE`)
- **TC-NFR-007** (structured JSON logging with `request_id` and secret scrubbing)

### Verification Results (actual command outputs)

- **Backend Python `.venv`:** CPython `3.13.18` created via `uv venv --python 3.13 .venv`; all 108 pinned packages from `backend/requirements.txt` and `backend/requirements-dev.txt` installed cleanly.
- **`ruff check .`:** Passed (`All checks passed!`).
- **`ruff format --check .`:** Passed (`47 files already formatted`).
- **`mypy app tests`:** Passed (`Success: no issues found in 46 source files`).
- **`lint-imports`:** Passed (`Contracts: 4 kept, 0 broken`; 2 expected warnings for Phase 5/6 ignored imports not yet present).
- **`lint-imports` negative check:** Temporary `import sqlalchemy` in `app/policies/_neg_check.py` failed as expected (`Contracts: 3 kept, 1 broken`, exit code `1`); file removed immediately after.
- **`pytest tests/ -v --cov=app --cov-report=term-missing`:** Passed (`10 passed in 0.92s`, **95% line coverage**).
- **Frontend `tsc --noEmit`:** Passed (exit code `0`) after adding `src/vite-env.d.ts` and `@testing-library/dom`.
- **Frontend `npx vitest run`:** Passed (`1 passed (1)` in `tests/App.test.tsx`).
- **Frontend `npm run build`:** Passed (`dist/` built in `138ms` with Vite `8.4.5`).
- **Frontend `npx eslint .`:** **FAILED** (exit code `2`) — `typescript-eslint` throws `Error: typescript-eslint does not support TS 7.0.` (`DEV-08`).
- **Frontend plain `npm install`:** **FAILED** with `ERESOLVE` (`openapi-typescript@7.13.0` and `typescript-eslint@8.77.0` peer conflicts with `typescript@7.1.2`); installed with `--legacy-peer-deps` temporarily pending `DEV-08` decision.
- **Node engine check (`[U]` in SRS 42.1 / 48.8):** `vite@8.4.5` requires `node: ^20.19.0 || >=22.12.0` (verified; host Node `v22.15.0` satisfies).
- **`docker compose config -q`:** Passed (exit code `0`).
- **`docker compose up`:** **NOT RUN** — Docker Desktop Linux engine is not currently running (`//./pipe/dockerDesktopLinuxEngine` not found).
- **`make lint test`:** GNU `make` is not installed in Windows PowerShell; individual commands executed directly instead.

### Deviations Recorded

- `DEV-01` — Canonical error module path (`app/core/errors.py` vs `app/errors.py`).
- `DEV-02` — Dataset path (`data/twiggy_genie_v1/` vs `dataset/` vs `backend/data/twiggy_genie_v1/`).
- `DEV-03` — Committed reference paths kept in place (`docs/`, `diagrams/` vs `docs/srs/`).
- `DEV-04` — Backend dependency pins aligned to SRS Ch 9.1.
- `DEV-05` — Project `.venv` uses CPython 3.13.18 alongside host Python 3.12.4.
- `DEV-06` — Extra/misplaced agent node stubs removed to enforce frozen 8-node graph.
- `DEV-07` — `Settings.token_pepper` default & production fail-fast validation.
- `DEV-08` — **OPEN:** `typescript@7.1.2` vs `openapi-typescript@7.13.0` / `typescript-eslint@8.77.0` peer conflict.

### Open Items Before Approving Phase 0 / Starting Phase 1

1. Decide **`DEV-08`** (`typescript@^5.9` recommended vs TS 6 side-by-side / alternate linter) so `frontend` installs cleanly without `--legacy-peer-deps` and `npm run lint` passes in CI.
2. Start Docker Desktop if you want to verify `docker compose up --build` serving `/healthz` (and for Phase 1 PostgreSQL 16 integration tests).
3. Confirm whether `docs/reference/desktop.ini` (accidentally tracked in git HEAD) may be removed.
4. Note: `npm install --legacy-peer-deps` reported 2 high severity vulnerabilities in `frontend/` (to be reviewed/resolved once `DEV-08` is settled).

- Live provider bake-off completed. Groq is first for latency and reliability. Gemini was updated from unavailable gemini-2.5-flash to gemini-3.5-flash-lite after the API returned HTTP 404. OpenRouter free routing passed structured JSON with higher latency.
- Phase 7 started from the SRS Chapter 34 event contract. The Genie page now
  renders streamed message and interrupt events, preserves approval controls,
  and shows a structured preview summary without exposing confirmation IDs.
  Three frontend tests, build, TypeScript, and ESLint pass.

The local isolated PostgreSQL Docker stack was unavailable during this run because Docker Desktop's Linux engine was stopped. Unit security and agent checks ran successfully. Database-backed integration and MCP isolation suites remain queued for the next CI run, where PostgreSQL is provisioned by the workflow.

GitHub Actions run 51618483652 provisioned PostgreSQL and completed the full
backend test suite, frontend checks, dependency audits, secret scan, and
generated OpenAPI verification successfully. Phase 8 now has CI-backed coverage
for the database-dependent security and isolation suites.
