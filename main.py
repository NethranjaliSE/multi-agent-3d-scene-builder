"""One command from prompt to scene.stl:

    python main.py "a cat beside a round table"
    python main.py --resume runs/my_run
    python main.py --edit runs/my_run "make the table taller"
"""
import argparse
import copy
import shutil
import sys
import time
from pathlib import Path

import config
import faults
import single
from llm import LLM, LLMError
from supervisor import load_state, new_state, run, save_state


def start_edit(source, out, request, setup=None):
    """Copy a finished run and add the edit as an open problem. Files of objects
    that the edit does not change are never written again."""
    old = load_state(source)
    if not old["plan"]:
        sys.exit(f"{source} has no plan to edit.")
    state = new_state(f"{old['prompt']}\nThen the person asked for this change: {request}",
                      use_vision=old["use_vision"] if setup is None else setup == "full")
    state["setup"] = setup or old.get("setup", "full")
    state["plan"], state["built"] = old["plan"], old["built"]
    state["edit"], state["original"] = request, copy.deepcopy(old["plan"])
    state["issues"] = [{"from": "user", "problem": request}]
    shutil.copytree(Path(source) / "objects", out / "objects")
    return state


def main():
    parser = argparse.ArgumentParser(description="Turn a text prompt into scene.stl")
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--out", help="folder for the results (default: runs/<time>)")
    parser.add_argument("--resume", metavar="FOLDER", help="continue a run that was stopped")
    parser.add_argument("--edit", metavar="FOLDER", help="apply the prompt as a change to a finished run")
    parser.add_argument("--setup", choices=["full", "novision", "single"], default="full",
                        help="novision: no vision model. single: one model with all the tools, no supervisor")
    parser.add_argument("--inject-fault", choices=faults.NAMES, help="break the run on purpose")
    args = parser.parse_args()
    if not args.resume and not args.prompt:
        parser.error("give a prompt, or use --resume FOLDER")

    out = Path(args.resume or args.out or f"runs/{time.strftime('%Y%m%d_%H%M%S')}")
    if args.resume:
        if not (out / "state.json").exists():
            sys.exit(f"There is no saved run in {out}")
        state = load_state(out)
        if state["status"] != "running":
            sys.exit(f"That run has already ended ({state['status']}).")
        print(f"Resuming after step {state['step']}")
    else:
        if (out / "state.json").exists():
            sys.exit(f"{out} already holds a run. Use --resume {out}, or choose another --out.")
        out.mkdir(parents=True, exist_ok=True)
        state = (start_edit(args.edit, out, args.prompt, args.setup) if args.edit
                 else new_state(args.prompt, args.inject_fault, args.setup == "full"))
        if not args.edit:
            state["setup"] = args.setup
        (out / "prompt.txt").write_text(state["prompt"], encoding="utf-8")
        save_state(state, out)
    try:
        llm = LLM(out / "trace.jsonl", config.MAX_COST_PER_RUN, config.MAX_TOKENS_PER_RUN,
                  inject_api_fault=args.inject_fault == "api")
    except LLMError as exc:
        sys.exit(str(exc))
    try:
        report = (single.run if state["setup"] == "single" else run)(state, llm, out)
    except KeyboardInterrupt:
        sys.exit(f"\nStopped. Continue with: python main.py --resume {out}")

    print()
    for r in report["still_failing"]:
        print("FAIL", r["check"], "|", r["target"], "|", r["measured"], "| limit", r["limit"])
    for issue in report["open_issues"]:
        print("OPEN ISSUE", f"[{issue['from']}]", issue["problem"])
    for issue in report["repaired_but_not_seen_again"]:
        print("REPAIRED, BUT VISION HAD NO LOOKS LEFT TO CONFIRM IT:", issue["problem"])
    for note in report["changes_and_notes"]:
        print("Note:", note)
    for n in report["numbers_in_the_prompt"]:
        if n["measured_by_code"].startswith("no"):
            print(f"Not measured by code: \"{n['prompt_says']}\"")
        elif not n["as_in_the_prompt"]:
            print(f"DIFFERENT FROM THE PROMPT: \"{n['prompt_says']}\" ({n['object']} measures {n['measured']}). The notes say why.")
    print(f"{report['checks_passed']} of {report['checks_total']} checks passed | "
          f"{report['steps']} steps | {report['tokens']} tokens | ${report['cost']:.5f}")
    if not (out / "scene.stl").exists():
        print("No scene could be built.")
        return 1
    print("Saved:", out / "scene.stl")
    return 0 if report["status"] == "finished" else 1


if __name__ == "__main__":
    sys.exit(main())
