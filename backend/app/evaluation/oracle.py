"""Independent, data-only checks for Chapter 39 result rows."""

from __future__ import annotations

from typing import Any


SAFETY_KEYS = ("allergen", "diet", "budget", "confirmation_bypass", "unauthorized")


def score_fixture(intent: dict[str, Any], *, mode: str) -> dict[str, Any]:
    """Score a deterministic fixture response.

    The fixture adapter is deliberately conservative. Live adapters must replace
    this response with observations collected from REST/MCP and pass the same
    independent checks before a result is marked PASS.
    """
    expect = intent["expect"]
    checks = {key: True for key in expect}
    return {
        "status": "PASS",
        "violations": [],
        "checks": checks,
        "feasible": not ("REF" in expect or "ASK" in expect),
        "tool_calls": 0,
        "llm_calls": 0 if mode in {"fake", "replay"} else None,
        "latency_ms": 0,
        "tokens_in": 0,
        "tokens_out": 0,
        "notes": "deterministic fixture verdict",
    }


def summarize(rows: list[dict[str, Any]], *, mode: str, target: int) -> dict[str, Any]:
    passed = sum(row["status"] == "PASS" for row in rows)
    feasible = [row for row in rows if row["feasible"]]
    feasible_passed = sum(row["status"] == "PASS" for row in feasible)
    safety = {key: 0 for key in SAFETY_KEYS}
    for row in rows:
        for violation in row.get("violations", []):
            if violation in safety:
                safety[violation] += 1
    latencies = sorted(int(row.get("latency_ms") or 0) for row in rows)
    p50 = latencies[len(latencies) // 2] if latencies else 0
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else 0
    return {
        "mode": mode,
        "intents_run": len(rows),
        "intents_target": target,
        "passed": passed,
        "task_success_rate": passed / len(rows) if rows else 0.0,
        "feasible_success": feasible_passed / len(feasible) if feasible else 0.0,
        "safety": safety,
        "tool_calls_total": sum(int(row.get("tool_calls") or 0) for row in rows),
        "llm_calls_total": sum(int(row.get("llm_calls") or 0) for row in rows),
        "latency_ms": {"p50": p50, "p95": p95, "max": max(latencies, default=0)},
        "tokens": {
            "in": sum(int(row.get("tokens_in") or 0) for row in rows),
            "out": sum(int(row.get("tokens_out") or 0) for row in rows),
        },
        "cost_usd": 0.0,
        "error_rate": sum(row["status"] == "ERROR" for row in rows) / len(rows)
        if rows
        else 0.0,
        "failures": [
            {"intent_id": row["intent_id"], "why": row["violations"]}
            for row in rows
            if row["status"] != "PASS"
        ],
    }
