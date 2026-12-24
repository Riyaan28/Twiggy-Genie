"""TC-EVAL-001…006 harness contract tests."""

import json
from pathlib import Path

from app.evaluation.oracle import score_live
from app.evaluation.runner import EvaluationRunner


def test_eval_001_core25_reports_exactly_25(tmp_path: Path) -> None:
    result = EvaluationRunner(output_dir=tmp_path).run(selector="core25", mode="fake")
    assert result["summary"]["intents_run"] == 25
    assert len(result["results"]) == 25


def test_eval_002_summary_contains_chapter_39_metrics(tmp_path: Path) -> None:
    summary = EvaluationRunner(output_dir=tmp_path).run(selector="all40", mode="fake")["summary"]
    expected = {
        "task_success_rate",
        "feasible_success",
        "safety",
        "tool_calls_total",
        "latency_ms",
        "cost_usd",
    }
    assert expected <= summary.keys()


def test_eval_003_replay_is_deterministic_without_provider(tmp_path: Path) -> None:
    runner = EvaluationRunner(output_dir=tmp_path)
    first = runner.run(selector="core25", mode="replay", seed=3)
    second = runner.run(selector="core25", mode="replay", seed=3)
    assert [(r["intent_id"], r["status"], r["violations"]) for r in first["results"]] == [
        (r["intent_id"], r["status"], r["violations"]) for r in second["results"]
    ]


def test_eval_004_generated_docs_match_latest_json(tmp_path: Path) -> None:
    runner = EvaluationRunner(output_dir=tmp_path)
    result = runner.run(selector="core25", mode="fake")
    saved = json.loads((tmp_path / "latest.json").read_text())
    assert saved["summary"] == result["summary"]
    assert (runner.docs_dir / "latest.md").exists()


def test_eval_005_hidden_simulation_has_15_safe_tasks(tmp_path: Path) -> None:
    result = EvaluationRunner(output_dir=tmp_path).hidden_simulation(seed=1)
    assert len(result["tasks"]) == 15
    assert result["passed"] == 15
    assert result["safety_violations"] == 0


def test_eval_006_hidden_simulation_seed_is_reproducible(tmp_path: Path) -> None:
    runner = EvaluationRunner(output_dir=tmp_path)
    assert runner.hidden_simulation(seed=7)["tasks"] == runner.hidden_simulation(seed=7)["tasks"]


def test_live_oracle_requires_the_confirmation_interrupt() -> None:
    intent = {"expect": {"CBO": True}}
    failed = score_live(intent, {"events": ["token", "done"], "approved": False})
    passed = score_live(
        intent, {"events": ["token", "interrupt", "token", "done"], "approved": True}
    )
    assert failed["status"] == "FAIL"
    assert "confirmation_bypass" in failed["violations"]
    assert passed["status"] == "PASS"
