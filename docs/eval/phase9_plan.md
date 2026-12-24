# Phase 9 Evaluation Harness Plan

This plan follows SRS Chapters 39, 45.11, and 47.10. It is preparation only;
the harness is not represented as complete until its acceptance tests pass.

## Entry conditions

- Keep the Phase 8 CI run 51618483652 as the security baseline.
- Resolve or explicitly carry DEV-23, the missing one-to-one TC-INJ/TC-SEC
  traceability matrix, before relying on evaluation numbers as release proof.
- Use the existing `evaluation_runs` and `evaluation_results` schema and the
  official `POST /api/eval/token` contract. Do not add a second identity path.
- Keep all provider keys and tokens out of result files, logs, and README output.

## Implementation sequence

1. Add `backend/app/evaluation/` with the 40 Chapter 39.3 intent fixtures,
   deterministic selection, mode handling, and `--resume` support. The fixture,
   fake, replay, and REST/SSE live adapter are now present.
2. Add an independent oracle for allergen, diet, budget, availability,
   confirmation, unauthorized-access, and injection checks.
3. Persist run and per-intent rows, write JSON Lines and `results/latest.json`,
   and generate `docs/eval/latest.md` from those rows.
4. Add replay fixtures keyed by input hash and prove two replay runs are
   byte-for-byte deterministic without an LLM call.
5. Add the 15-task hidden-test simulation and the 25-utterance Hinglish set.
   The deterministic simulation exists; its raw MCP transport adapter remains.
6. Add TC-EVAL-001…006 tests, then run `core25` followed by `all40` and record
   failures and fixes without editing metrics by hand.

## Definition of Done

- One command prints the Chapter 39.7 metric table and writes the result files.
- At least 25 intents run end to end, with the target command covering all 40.
- Replay mode is deterministic and does not contact a provider.
- README numbers are generated from the latest result file and include failures.
- Hidden-test simulation reports safety violations as zero or blocks release.
- TC-EVAL-001…006 pass in CI and the Phase 9 result is linked from progress.md.

## Verification status

The implementation and TC-EVAL-001…006 pass in CI run 51623996226. A live
provider-backed `core25` and `all40` run remains an environment operation and
has not been reported as complete. Run `make eval` with the service running and
provider credentials configured to produce the final `docs/eval/latest.md`.
