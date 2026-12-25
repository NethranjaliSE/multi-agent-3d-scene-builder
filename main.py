"""One command from prompt to scene.stl:

    python main.py "a cat beside a round table"
"""
import argparse
import sys
import time
from pathlib import Path

import config
from llm import LLM, BudgetExceeded, LLMError
from planner import make_plan
from scene import save_scene


def main():
    parser = argparse.ArgumentParser(description="Turn a text prompt into scene.stl")
    parser.add_argument("prompt")
    parser.add_argument("--out", help="folder for the results (default: runs/<time>)")
    parser.add_argument("--inject-fault", choices=["api"], help="break the run on purpose")
    args = parser.parse_args()

    out = Path(args.out or f"runs/{time.strftime('%Y%m%d_%H%M%S')}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "prompt.txt").write_text(args.prompt, encoding="utf-8")
    try:
        llm = LLM(out / "trace.jsonl", max_cost=config.MAX_COST_PER_RUN,
                  inject_api_fault=args.inject_fault == "api")
        plan, solids, problems = make_plan(llm, args.prompt)
    except (LLMError, BudgetExceeded, RuntimeError) as exc:
        sys.exit(f"Stopped: {exc}")

    results = save_scene(plan, solids, out)
    failed = [r for r in results if not r["passed"]]
    for r in failed:
        print("FAIL", r["check"], "|", r["target"], "|", r["measured"], "| limit", r["limit"])
    for p in problems:
        print("STILL WRONG:", p)
    for note in plan["notes"]:
        print("Note:", note)
    print(f"{len(results) - len(failed)} of {len(results)} checks passed | cost ${llm.cost:.5f}")
    print("Saved:", out / "scene.stl")
    return 1 if failed or problems else 0


if __name__ == "__main__":
    sys.exit(main())
