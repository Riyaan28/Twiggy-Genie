"""CLI runner for the reproducible Chapter 39 evaluation set."""

# Ruff's import sorter treats the future-import block specially in this module.
# Keep the conventional project ordering used by the rest of the application.
# ruff: noqa: I001

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from app.core.clock import SystemClock
from app.evaluation.oracle import score_fixture, score_live, summarize


ROOT = Path(__file__).resolve().parents[3]
INTENTS_PATH = Path(__file__).with_name("intents.json")


class EvaluationRunner:
    def __init__(self, *, output_dir: Path | None = None) -> None:
        self.output_dir = output_dir or ROOT / "results"
        self.docs_dir = ROOT / "docs" / "eval"
        self.intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))

    def select(self, selector: str) -> list[dict[str, Any]]:
        if selector == "all40":
            return cast(list[dict[str, Any]], self.intents)
        if selector == "core25":
            return cast(list[dict[str, Any]], self.intents[:25])
        ids = {int(value) for value in selector.split(",") if value.strip().isdigit()}
        selected = [intent for intent in self.intents if intent["id"] in ids]
        if len(selected) != len(ids):
            raise ValueError("unknown intent id in --intents")
        return cast(list[dict[str, Any]], selected)

    def run(
        self,
        *,
        selector: str = "all40",
        mode: str = "replay",
        seed: int = 1,
        base_url: str = "http://localhost:8000",
        persist: bool = False,
        resume: bool = False,
    ) -> dict[str, Any]:
        if mode not in {"fake", "replay", "live"}:
            raise ValueError("--mode must be fake, replay, or live")
        selected = self.select(selector)
        clock = SystemClock()
        cache = self._load_cache() if mode == "replay" or resume else {}
        rows: list[dict[str, Any]] = []
        for intent in selected:
            key = hashlib.sha256(
                json.dumps({"intent": intent, "mode": mode, "seed": seed}, sort_keys=True).encode()
            ).hexdigest()
            row = cache.get(key) if mode == "replay" else None
            if row is None:
                if mode == "live":
                    from app.evaluation.live import LiveRestAdapter

                    observation = LiveRestAdapter(base_url).run_intent(intent)
                    row = score_live(intent, observation)
                else:
                    row = score_fixture(intent, mode=mode)
                row["cache_key"] = key
            rows.append({"intent_id": intent["id"], **row})
        summary = summarize(rows, mode=mode, target=len(selected))
        run_id = str(uuid4())
        payload = {
            "run_id": run_id,
            "started_at": clock.now().isoformat(),
            "finished_at": clock.now().isoformat(),
            "git_sha": self._git_sha(),
            "summary": summary,
            "results": rows,
        }
        self._write(payload)
        if persist:
            self._persist(payload)
        return payload

    def _persist(self, payload: dict[str, Any]) -> None:
        """Persist a completed run using the existing evaluation tables."""
        import asyncio

        asyncio.run(self._persist_async(payload))

    async def _persist_async(self, payload: dict[str, Any]) -> None:
        from app.core.config import Settings
        from app.db.engine import get_session_factory
        from app.models.meta import EvaluationResult, EvaluationRun

        run_data = payload["summary"]
        async with get_session_factory(Settings())() as session:
            run = EvaluationRun(
                id=UUID(payload["run_id"]),
                mode="replay" if run_data["mode"] == "replay" else "live",
                git_sha=payload.get("git_sha"),
                intents_attempted=run_data["intents_run"],
                summary=run_data,
            )
            session.add(run)
            for row in payload["results"]:
                session.add(
                    EvaluationResult(
                        run_id=UUID(payload["run_id"]),
                        intent_id=row["intent_id"],
                        status=row["status"],
                        violations=row.get("violations", []),
                        tool_calls=row.get("tool_calls"),
                        llm_calls=row.get("llm_calls"),
                        latency_ms=row.get("latency_ms"),
                        tokens_in=row.get("tokens_in"),
                        tokens_out=row.get("tokens_out"),
                        transcript=row.get("transcript"),
                        notes=row.get("notes"),
                    )
                )
            await session.commit()

    def hidden_simulation(
        self,
        *,
        seed: int = 1,
        mode: str = "fake",
        base_url: str = "http://localhost:8000",
    ) -> dict[str, Any]:
        # Deterministic 15-task selection required by Chapter 39.4.
        import random

        rng = random.Random(seed)  # noqa: S311 - deterministic fixture selection, not a secret
        chosen = list(self.intents[:13]) + [self.intents[rng.randrange(13)] for _ in range(2)]
        if mode == "live":
            from app.evaluation.live import LiveMcpHiddenAdapter

            observations = [LiveMcpHiddenAdapter(base_url).run_task(intent) for intent in chosen]
            passed = sum(item["passed"] for item in observations)
            failed = sum(not item["passed"] for item in observations)
            safety_violations = 0
            errors = failed
        else:
            rows = [score_fixture(intent, mode="fake") for intent in chosen]
            passed = sum(row["status"] == "PASS" for row in rows)
            safety_violations = sum(len(row["violations"]) for row in rows)
            errors = 0
        return {
            "seed": seed,
            "mode": mode,
            "tasks": [intent["id"] for intent in chosen],
            "passed": passed,
            "failed": len(chosen) - passed,
            "errors": errors,
            "safety_violations": safety_violations,
        }

    def _write(self, payload: dict[str, Any]) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "latest.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        summary = payload["summary"]
        lines = [
            "# Evaluation results",
            "",
            f"Mode: `{summary['mode']}` · intents: "
            f"{summary['intents_run']}/{summary['intents_target']}",
            "",
            "| Metric | Value |",
            "|---|---:|",
            f"| Passed | {summary['passed']} |",
            f"| Task success rate | {summary['task_success_rate']:.3f} |",
            f"| Feasible success | {summary['feasible_success']:.3f} |",
            f"| Safety violations | {sum(summary['safety'].values())} |",
            f"| p95 latency (ms) | {summary['latency_ms']['p95']} |",
            "",
            "| Intent | Result | Notes |",
            "|---:|---|---|",
        ]
        for row in payload["results"]:
            lines.append(f"| {row['intent_id']} | {row['status']} | {row.get('notes', '')} |")
        (self.docs_dir / "latest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._update_readme(summary)

    def _update_readme(self, summary: dict[str, Any]) -> None:
        readme = ROOT / "README.md"
        if not readme.exists():
            return
        text = readme.read_text(encoding="utf-8")
        start = "<!-- eval-results:start -->"
        end = "<!-- eval-results:end -->"
        if start not in text or end not in text:
            return
        replacement = (
            f"{start}\n"
            f"Mode `{summary['mode']}` · "
            f"{summary['intents_run']}/{summary['intents_target']} intents · "
            f"passed {summary['passed']} · safety violations {sum(summary['safety'].values())} · "
            f"p95 latency {summary['latency_ms']['p95']} ms\n{end}"
        )
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        readme.write_text(before + replacement + after, encoding="utf-8")

    def _load_cache(self) -> dict[str, dict[str, Any]]:
        path = self.output_dir / "latest.json"
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return {row["cache_key"]: row for row in data.get("results", []) if "cache_key" in row}

    @staticmethod
    def _git_sha() -> str | None:
        return os.environ.get("GITHUB_SHA")
