# SRS compliance review

This review records implemented changes and their verification. Passing existing tests does not establish complete compliance with Chapters 16–36. Live browser and provider acceptance checks listed below remain outstanding.

GitHub Actions run 51996432637 passed for commit a5927ef. It ran the full backend suite against PostgreSQL, frontend tests/lint/build, type checks, import boundaries, generated OpenAPI verification, dependency audits, and secret scanning. This establishes regression-suite success, while the dedicated acceptance gaps below remain open.

| Requirement | Status | Modified files | Test evidence |
| --- | --- | --- | --- |
| Exact 32-character confirmation suffix | Partial | services/confirmation.py, services/orders.py, services/groups.py, schemas/mcp.py | Type check passed. Database placement regression pending. |
| Strict conversation request schemas | Complete | api/routers/conversations.py | Shared Contract base and unknown-field tests pass in CI. |
| 30 user turns/minute; 20 guest joins/IP/minute | Partial | api/routers/conversations.py, api/routers/groups.py | Implemented with existing limiter. Boundary and isolation tests pending. |
| Incorrect participant secrets return 404 | Partial | services/groups.py, api/routers/groups.py | Implemented. REST/MCP isolation regression pending. |
| Group preview output compatibility | Partial | mcp/tools_genie.py | Canonical preview schema used; type check passed. Live group acceptance pending. |
| Automatic sign-out on authenticated 401 | Partial | frontend/src/services/api.ts, frontend/src/App.tsx | Production build passed. Browser expiry test pending. |
| Weather context display | Partial | frontend/src/App.tsx | Field names aligned with API. Production build passed. Live weather check pending. |
| Genie card identifiers and LLM option context | Partial | frontend/src/App.tsx, agent/nodes/understand.py | IDs displayed and supplied in structured options. Conversation acceptance pending. |
| Unicode/control/bidirectional catalogue cleanup | Complete | core/catalogue_text.py, seed/loader.py, services/catalogue.py | Normalization regression passes in CI; dataset IDs preserved. |
| Full TC-INJ and TC-SEC matrix across all adapters | Partial | Existing security suites | 22 combined security/agent tests passed; full matrix audit pending. |
| Home, settings, address, detail and evaluation screens | Partial | Existing frontend | Required screen/workflow audit pending. |
| Cart quantity/removal/validation/countdown | Pending | Existing Checkout | Full implementation and acceptance pending. |
| Chapters 16–36 final acceptance | Pending | — | Full backend/frontend CI and live end-to-end evaluation must pass before completion. |

Provider keys are present locally. Credential presence does not establish provider availability or a successful live evaluation. The existing docs/eval/latest.md is a fake-mode evaluation and is not live acceptance evidence.

## Current verification

The Prompt 5 implementation now also includes catalogue Unicode/control/bidirectional cleanup at ingestion and catalogue reads, shared group output schemas, usable group invitation URLs, home/settings/order-detail/development-console screens, address and budget fields, cart quantity/removal/validation, and preview expiry feedback. These replace the earlier pending implementation notes above. Browser acceptance is still pending for these workflows.

Local checks passed with 29 focused security and agent tests, 4 frontend tests, backend type checking, frontend linting, and a production build. New tests explicitly cover catalogue normalization, unknown conversation fields, exact confirmation lengths, and rate-limit key isolation.

| SRS chapter | Status | Evidence / remaining acceptance |
| --- | --- | --- |
| 16 Graph recovery, responses, audit | Partial | Graph tests pass; retry idempotency and every node audit path require expanded acceptance. |
| 17 Model routing | Partial | Existing router retained; live-provider evaluation pending. |
| 18 Decisions | Partial | Alternatives and proposals exist; replacement execution acceptance pending. |
| 19 Memory | Partial | Preferences, checkpoints and preview restore implemented; idle cleanup only runs on startup. |
| 20 Authentication | Partial | Existing isolation tests; complete endpoint matrix not independently re-audited. |
| 21 Authorization | Partial | Ownership services retained; full cross-adapter matrix pending. |
| 22 Guardrails | Partial | Existing focused safety tests pass; full live graph matrix pending. |
| 23 Injection | Partial | Catalogue normalization implemented and tested; full TC-INJ matrix pending. |
| 24 Rate limits | Partial | Required limits implemented; limiter isolation tested; HTTP boundary tests pending. |
| 25 Errors | Partial | Existing shared errors and frontend 401 handling; browser expiry acceptance pending. |
| 26–27 Lifecycle and simulator | Partial | Existing CI coverage; dedicated restart/concurrency acceptance pending. |
| 28 Voice | Partial | Disclosure, speech output, and tap acknowledgement present; confidence, auto-send, and live browser tests pending. |
| 29 Multilingual | Partial | Focused tests pass; actual-provider 25-utterance acceptance pending. |
| 30 Groups | Partial | Guest/host screens, links and services implemented; full B3 live demo pending. |
| 31 Context suggestions | Partial | Cache upsert, retry, preference ranking and weather fields implemented; live provider acceptance pending. |
| 32–33 Frontend | Partial | Required routes and cart controls implemented; browser accessibility/workflow acceptance pending. |
| 34 SSE | Partial | Graph updates and reconnect paths exist; group journal is process-local and guest limits are token-scoped. |
| 35–36 Contracts/resume | Partial | Strict schemas, confirmation format, canonical group outputs and preview restoration implemented; full contract suite delegated to CI. |

Full SRS compliance is not established by this report. Remaining partial rows must pass their acceptance checks before they can be marked complete.

## Follow-up verification

| Requirement | Status | Modified files | Test evidence |
| --- | --- | --- | --- |
| Atomic cart replacement | Complete | `agent/nodes/act.py`, `agent/nodes/route.py`, `services/cart.py`, `mcp/tools_genie.py` | PostgreSQL integration tests verify guarded replacement, rollback on an ineligible dish and rejection of stale cart versions. |
| Low-confidence voice safety | Complete | `services/conversations.py`, `api/routers/conversations.py`, `frontend/src/App.tsx` | PostgreSQL integration test verifies read-back leaves a pending gate untouched. Local live API smoke test returned a read-back without a tool event. |
| Group SSE replay after service recreation | Complete | `services/groups.py`, `api/routers/groups.py`, `0004_group_stream_events.py` | PostgreSQL integration test recreates the service and retrieves a previously observed update by cursor. The journal retains the last 100 observed snapshots per group. |
| Live weather and Genie recommendation | Complete | Existing suggestion service and Genie graph | Local application smoke test returned live Open-Meteo context and Groq-backed recommendation cards through SSE. |
| Production browser acceptance | Pending | — | The public Render readiness endpoint returned HTTP 502. Local API verification is recorded separately. |

The follow-up adds a PostgreSQL table beyond the Chapter 11 baseline to persist public group snapshots. Observed snapshots survive process restarts. Changes between polls can be represented by one snapshot. Full production browser, microphone and accessibility acceptance and the complete security matrix remain open.
