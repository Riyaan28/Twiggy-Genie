from __future__ import annotations

import argparse
import json

from app.evaluation.runner import EvaluationRunner


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Twiggy Genie Chapter 39 evaluation harness"
    )
    parser.add_argument("--intents", default="all40", help="core25, all40, or comma-separated IDs")
    parser.add_argument("--mode", choices=("fake", "replay", "live"), default="replay")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--persist", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--hidden", action="store_true", help="run the 15-task hidden simulation")
    args = parser.parse_args()
    runner = EvaluationRunner()
    if args.hidden:
        print(
            json.dumps(
                runner.hidden_simulation(
                    seed=args.seed, mode=args.mode, base_url=args.base_url
                ),
                indent=2,
                sort_keys=True,
            )
        )
        return
    result = runner.run(
        selector=args.intents,
        mode=args.mode,
        seed=args.seed,
        base_url=args.base_url,
        persist=args.persist,
        resume=args.resume,
    )
    print(json.dumps(result["summary"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
