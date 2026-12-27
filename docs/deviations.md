# Twiggy Genie — Deviation and Question Register

Recorded per SRS Chapter 47.9. Whenever the specification conflicts with itself, existing repository artifacts, or upstream packages, the conflict is recorded here instead of silently guessing.

---

## DEV-09 — Base name count in the shipped dataset

Chapter 10.2 describes 46 base dishes, while 10.5 specifies removal of one trailing variant suffix. The source includes both `Veg Thali (Coastal)` and names such as `Veg Thali (Coastal) (Combo)`. Applying the specified transformation once produces 47 stored names. Removing suffixes repeatedly would produce 46 and change the stored contract.

The seed preserves the one-suffix transformation. Tests verify 47 stored names and consistent diet and allergen signatures. The source files remain unchanged. Review this distinction when implementing name matching.

## DEV-10 — Private MCP surface in diagram D01

D01 labels the private server `/genie-mcp`, which could be read as an HTTP route. Chapters 7 and 14 explicitly describe the name as in-process only, as does D02. The normative text takes precedence under 47.2. No public route will be mounted for the private server.

## DEV-11 — Runtime dependency and security corrections

The Chapter 9 SQLAlchemy pin requires the `asyncio` extra for the async engine in a clean container. The pin remains unchanged and the extra supplies greenlet. Runtime and development dependencies now have hashed Python locks per 42.2. The existing test-only jsdom dependency was updated to 29.1.1 to resolve the reported high-severity parse5 advisories. These changes leave application contracts unchanged.

## DEV-01 — Canonical path of the error module (`app/core/errors.py` vs `app/errors.py`)

- **Where:** SRS Chapter 8.1 (`backend/app/core/ # config, errors, logging, ...`) vs SRS Chapter 37.1 (`One module, app/errors.py, defines AppError(...)`).
- **Issue:** Two different paths are named for the single error module.
- **Options:**
  1. Keep `backend/app/core/errors.py` as canonical (matches Chapter 8.1 folder spec and keeps `app/` root clean).
  2. Place the module at `backend/app/errors.py` (matches Chapter 37.1 prose).
- **Recommended & current conservative implementation:** Option 1 (`backend/app/core/errors.py`). No duplicate file is created.
- **Frozen interfaces affected:** Error catalogue & `AppError` import path (Ch 37, 46.4).

---

## DEV-02 — Competition dataset directory location (`data/twiggy_genie_v1/` vs `dataset/` vs `backend/data/twiggy_genie_v1/`)

- **Where:** Existing git repository HEAD (`data/twiggy_genie_v1/`) vs SRS Chapter 8.1 (`dataset/`) vs SRS Chapter 42.6 (`backend/data/twiggy_genie_v1/`).
- **Issue:** Three different paths are referenced for the read-only competition dataset. The repository already tracks the official 6 files at `data/twiggy_genie_v1/`.
- **Options:**
  1. Preserve `data/twiggy_genie_v1/` untouched, remove the empty duplicate `dataset/` folder, and configure `DATASET_DIR=data/twiggy_genie_v1` in `Settings`.
  2. Move the tracked dataset to `dataset/` (breaks paths referenced in existing git history and user instructions).
  3. Copy files into multiple locations (creates duplication risk).
- **Recommended & current conservative implementation:** Option 1 (`data/twiggy_genie_v1/`, untouched, read-only). `DATASET_DIR` is overridden to `/app/data/twiggy_genie_v1` in Docker Compose/Dockerfile.
- **Frozen interfaces affected:** None (seed loader in Phase 1 will read `Settings.dataset_dir`).

---

## DEV-03 — Preserving committed reference paths (`docs/Twiggy_Genie_W5_Complete_SRS.md`, `docs/reference/`, `diagrams/`)

- **Where:** Existing git repository HEAD vs SRS Chapter 8.1 (`docs/srs/`).
- **Issue:** SRS Chapter 8.1 prescribes `docs/srs/` for the SRS and diagrams, whereas the committed repo places them at `docs/Twiggy_Genie_W5_Complete_SRS.md`, `docs/reference/`, and `diagrams/`.
- **Options:**
  1. Preserve committed reference paths in place and create the new `docs/eval/` and `docs/decisions/` folders from Chapter 8.1.
  2. Move committed files into `docs/srs/` (breaks user-specified paths).
- **Recommended & current conservative implementation:** Option 1 (no committed reference files moved or deleted). `docs/reference/desktop.ini` (accidentally committed Windows metadata file) was approved for removal by the project owner and deleted; `desktop.ini` is ignored in `.gitignore`.
- **Frozen interfaces affected:** None.

---

## DEV-04 — Backend dependency version alignment with SRS Chapter 9.1

- **Where:** Existing untracked `backend/requirements*.txt` (created before this audit) vs SRS Chapter 9.1/9.10.
- **Issue:** The prior scaffold pinned older/incompatible versions (`uvicorn==0.29.0`, `ruff==0.4.2`, `mypy==1.8.0`, `pytest==8.2.0`, `import-linter==0.1.0`), omitted required runtime/dev packages, and had trailing literal `EOF` tokens causing syntax errors.
- **Resolution:** Updated `backend/requirements.txt` and `backend/requirements-dev.txt` to match the exact SRS Chapter 9.1 verified pins. Verified on 2026-12-23 in `.venv` (CPython 3.13.18): all 108 packages resolved and installed cleanly via `uv pip install`.
- **Frozen interfaces affected:** None.

---

## DEV-05 — System Python vs project `.venv` Python version

- **Where:** SRS Chapter 9.1 & 42.1 (Python 3.13, sandbox 3.13.18) vs host default `python` (`3.12.4`).
- **Issue:** The Windows host's default `python` on `PATH` is `3.12.4` (also noted as safe fallback in Ch 9.1).
- **Resolution:** Created project `.venv` with `uv venv --python 3.13 .venv`, which installed `CPython 3.13.18` — matching the SRS sandbox version exactly. `backend/pyproject.toml` allows `>=3.12,<3.14` for developer convenience.
- **Frozen interfaces affected:** None.

---

## DEV-06 — Removal of extra/misplaced agent node files

- **Where:** Existing untracked `backend/app/agent/nodes/{error,meta,state}.py` vs SRS Chapter 8.1, Chapter 16, and Chapter 47.13.
- **Issue:** W5 freezes the LangGraph agent at **exactly 8 nodes** (`load_and_sniff`, `understand`, `route`, `clarify_gate`, `act`, `human_gate`, `place`, `respond`). `recover` must stay a conditional-edge function in `app/agent/edges.py`, and `GenieState` belongs in `app/agent/state.py`.
- **Resolution:** Removed empty stub files `backend/app/agent/nodes/{error,meta,state}.py` and created stubs at `backend/app/agent/{state,edges,graph}.py`.
- **Frozen interfaces affected:** LangGraph topology (Ch 16–17, 46.4).

---

## DEV-07 — `Settings.token_pepper` default & startup validation

- **Where:** SRS Chapter 42.4 (`TOKEN_PEPPER | Required: yes | Default (dev): none`) vs Chapter 42.4.1 (`.env.example` placeholder) and Ruff `S105` lint check.
- **Issue:** A hard-coded non-empty default triggers `S105` and risks silently running production with a weak pepper. Conversely, making `token_pepper` strictly required with no default prevents importing `app.main` for OpenAPI generation when `.env` is absent.
- **Recommended & current conservative implementation:** `token_pepper: str = Field(default="")`, with `Settings.validate_runtime()` called in `create_app()` which raises `ValueError` in `production` if `len(token_pepper) < 32` or if `enable_test_hooks` is `True`.
- **Frozen interfaces affected:** `Settings` (Ch 42.4).

---

## DEV-08 — Frontend peer dependency conflict with `typescript@7.1.2`

- **Where:** SRS Chapter 9.1 (`typescript 7.1.2`, `openapi-typescript 7.13.0`, `eslint` ecosystem).
- **Issue:**
  - `openapi-typescript@7.13.0` (latest on npm) declares `peerDependencies: { typescript: '^5.x' }`.
  - `typescript-eslint@8.77.0` (latest on npm) declares `peerDependencies: { typescript: '>=4.8.4 <6.1.0' }`.
  - Plain `npm install` fails with `ERESOLVE` when `typescript@7.1.2` is pinned.
  - With `--legacy-peer-deps`, running `npx eslint .` crashes immediately with:
    `Error: typescript-eslint does not support TS 7.0.`
    (upstream issue `typescript-eslint/typescript-eslint#10940`).
- **Options:**
  1. Pin `typescript` to `5.9.x` (clean `npm install` with no `--legacy-peer-deps`; works with `openapi-typescript@7.13.0`, `typescript-eslint@8.77.0`, `vite@8.4.5`, and `vitest@5.1.2`; deviates from SRS Ch 9.1 `7.1.2`).
  2. Keep `typescript@7.1.2` for `tsc` and install TypeScript 6 side-by-side (`npm:@typescript/ts6`) or use Biome/oxlint instead of `typescript-eslint`.
- **Resolution:** Owner approved Option 1 (`5.9.x`) on 2026-12-23. Because npm has no final `5.9.0` release (only `5.9.2` and `5.9.3`), pinned `typescript` to `5.9.3` in `frontend/package.json` (plain `npm install`, `tsc`, `eslint`, `vitest`, and `vite build` all clean).
- **Status:** **RESOLVED (2026-12-23).**
- **Frozen interfaces affected:** Frontend toolchain only (no API/DB/MCP contract affected).
---

## DEV-12 — Evaluation budget storage

FR-AUTH-006 permits integer budgets from 1 to 100000 while Chapter 11.4
constrains the stored profile budget to 50–20000. The owner approved widening
the database constraint in migration `0002_eval_budget`. Normal profile PATCH
continues to enforce 50–20000 or null. The downgrade rejects out-of-range
stored values until they are explicitly resolved.

## DEV-13 — Evaluation retention

FR-AUTH-008 and Chapter 44.7 describe deleting expired evaluation users, while
the privacy retention table specifies a 48-hour purge after creation. The
startup and issue sweeps retain records until 48 hours, count only live tokens
toward capacity, and reject expired tokens immediately. Audit rows older than
30 days are pruned in the same sweep. Checkpoint pruning remains for the agent phase.

## DEV-14 — Optional profile fields

Chapter 36.3 mentions optional `spice_pref`, and the UI description mentions
editing it. Chapter 11.4 has no corresponding profile column and
FR-PROFILE-001 does not list it in PATCH. No schema column is added. The optional
field is omitted and unsupported PATCH fields are rejected. `usual_orders` is
empty until preference memory is implemented. Revisit the UI contract in its
scheduled phase.

## DEV-15 — Public city count rate limit

Chapter 20.3 marks public endpoints as rate limited, while Chapter 24.2 gives
no limit for city counts. The public city endpoint uses 300 requests per minute
per IP, matching the general REST limit in Chapter 24.2.
---

## DEV-16 — Simulation scale in the existing order schema

The schema stores integer stage offsets and schedule mode. The REST response
reconstructs the scale from the PREPARING offset. The documented scales of 1
and 10 are exact. Custom scales that round to the same offset can share the
same reported scale. Stored transition times remain authoritative.

## DEV-17 — Checkout state and confirmation expiry

The preview stores its supplied cap on the cart so placement can recreate the
preview using the frozen confirmation schema. A delivery address or location
edit invalidates an issued cart confirmation. The claim rejects expired
confirmations by timestamp. An attempt to place an expired confirmation also
records EXPIRED before returning the error.

## DEV-18 — Cart price fields

TC-CART-014 describes ignoring a client-supplied price. The Chapter 13.4 cart
body omits price, so the API rejects a submitted price as an unknown field.
Accepted edits always derive their prices from the catalogue.

## DEV-19 — SDK tool registration

The public and private servers use the pinned SDK's low-level Server callbacks.
Each registry entry exports its Pydantic input and output schemas explicitly.
This preserves top-level tool arguments and lets the shared validator map a
missing confirmation ID to the specified domain error.

## DEV-20 — Private tools with later service dependencies

The Phase 5 registry includes the five private recommendation, memory, and
group registrations named in Chapter 14.8. Their later-phase service handlers
are unavailable and return GATEWAY_DEGRADED without performing a write. All
eight core tool handlers run on both transports and the fallback.

## DEV-21 — Phase 6 provider bake-off

No provider credentials or model IDs were configured in the workspace, so a
live structured-output bake-off could not run. The router supports configured
Gemini, Groq, and OpenRouter OpenAI-compatible endpoints, applies a 10-second
provider timeout, and falls back in configured order. The tested agent path
uses a fake LLM and remains deterministic without credentials.

## DEV-22 — Provider bake-off result

Live structured-output bake-off on 2026-12-24 used three identical JSON prompts and three runs per provider. Groq openai/gpt-oss-120b produced 3/3 valid responses with approximately 502–707 ms latency. Gemini gemini-3.5-flash-lite produced 1/1 valid retest at approximately 1530 ms after the previous gemini-2.5-flash ID returned HTTP 404. OpenRouter openrouter/free produced 3/3 valid responses with approximately 3489 ms on the retest and 6254–8192 ms in the initial run. Local .env now uses LLM_PROVIDER_ORDER=groq,gemini,openrouter.

---

## DEV-23 — Phase 8 matrix traceability

The Phase 8 CI run is green and exercises the implemented security controls,
database-backed isolation paths, MCP checks, graph policy checks, headers,
limits, audit scrubbing, and dependency scans. The repository does not yet
contain a dedicated one-to-one test matrix named TC-INJ-001…010 and
TC-SEC-001…010 that drives every case through REST, MCP, and the graph. The
existing coverage is retained and no control is weakened. Phase 9 must either
add those traceable cases or record the exact existing test that proves each
row before using the harness as release evidence.

**Status:** Open; no production behavior change.

---

## DEV-24 — Phase 9 live adapter and persistence

The first Phase 9 increment implemented the fixture, oracle, fake/replay modes,
result files, README generation, and hidden simulation. The REST/SSE live
adapter and optional persistence are now implemented, but no live `all40` run
has been recorded with real observations. The hidden simulation now has a raw
MCP transport adapter, but it has not yet been run against a live service in
this environment.

**Status:** Open; implementation and CI verification complete, live evaluation pending.

## Genie voice live verification

SRS Chapter 28.8 includes a live Chrome microphone demo. Speech lifecycle
and transcript submission were exercised with browser API fixtures. A
physical microphone and the vendor's transcription service were not
verified in this pass. No server audio transcription service was added.

## Phase 3 — Real-time schedule and enforced restaurant hours

The Phase 3 request overrides the Chapter 27 default demo scale and the
Chapter 22 advisory-hours policy. New orders default to an unscaled server
schedule. Their acceptance/cancellation window is included in the total
preparation interval, and delivery uses the persisted ETA deadline. Existing
orders retain their original schedule. Development can explicitly opt into a
demo scale. Opening hours in Asia/Kolkata and the restaurant's operational
flag are both enforced in application environments. The prior advisory mode
is retained for explicitly configured legacy test fixtures only.

## Phase 4 — Authenticated group membership and shared cart

Chapters 13.7 and 30 define the invite-based guest flow and the host's full
view. Phase 4 extends the existing join route with account-backed membership
and adds member-only cart reads, writes and SSE snapshots. Invite holders who
join as guests continue to see display names and totals through the public
stream. Account-backed membership returns a group ID and uses the account's
bearer for edits. A private cart reconnect delivers the current saved snapshot.
The public stream retains its existing replay journal.

## Phase 5 — Group delivery and shared order access

The Phase 5 request makes a delivery address and coordinates compulsory for
group checkout. Chapter 30's host-address rule still applies. Preview requires
the leader's saved address, bounded coordinates and a city matching the
restaurant. The preview snapshot includes that destination, and placement
rejects a changed destination. Address confirmation is presented alongside the
leader's checkout review. Active authenticated members can read the resulting
order through the existing order APIs and SSE, including its saved delivery
details. Guest invite streams retain their limited public summary.

