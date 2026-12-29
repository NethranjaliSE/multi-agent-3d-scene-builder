"""Shows a finished run as one readable trace: every step, and every model call.

    python show_trace.py runs/fault_missing    prints one run
    python show_trace.py --faults              writes FAULTS.md for the four saved fault runs

Nothing is made up here. The steps come from state.json and the model calls from trace.jsonl.
"""
import json
import sys
from pathlib import Path

FAULTS = {
    "float": "Lifts the mug of prompt 2 by 5 mm.",
    "tear": "Deletes 20 triangles from one object of prompt 2.",
    "missing": "Removes one mushroom of prompt 5 from the scene and from the plan.",
    "api": "Makes the first two model calls fail with a rate-limit error.",
}


def load(folder):
    folder = Path(folder)
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    lines = (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    return state, [json.loads(line) for line in lines if line.strip()]


def steps(state):
    """[(number, agent, reason, result, mark)]. The fault gets its own line, where code broke the scene."""
    out, broken, open_problem = [], False, False
    for h in state["history"]:
        agent, result, mark = h["agent"], h["result"], ""
        if broken:
            bad = ("Failed:" in result if agent == "checker" else
                   agent == "auditor" and not result.startswith("Everything") or agent == "vision" and " issue(s): " in result)
            if bad:
                open_problem, mark = True, "CAUGHT"
            elif open_problem and agent in ("fixer", "modeller", "builder"):
                mark = "FIXED"
            elif agent == "checker":
                open_problem = False
        out.append((h["step"], agent, h["reason"], result, mark))
        if agent == "builder" and state.get("fault_log") and not broken:
            broken = True
            out.append(("", "the fault", "code breaks the scene, and no agent is told", state["fault_log"], "FAULT"))
    return out


def calls(trace):
    for i, t in enumerate(trace, 1):
        ok = "ok" if t.get("ok") else f"FAILED, waited {t.get('wait', 0):g} s: {t.get('error', '')}"
        yield (i, t["agent"], t["model"].split("/")[-1], t.get("reason", ""), ok,
               (t.get("tokens_in") or 0) + (t.get("tokens_out") or 0), t.get("cost") or 0, t.get("seconds") or 0)


def cut(text, size):
    text = " ".join(str(text).split()).replace("|", "/")
    return text if len(text) <= size else text[:size - 3].rstrip() + "..."


def show(folder):
    state, trace = load(folder)
    print(f"Prompt: {state['prompt']}\n\nSTEPS")
    for number, agent, reason, result, mark in steps(state):
        print(f"{number or '!!':>3} {agent:<10} {mark:<7} {cut(result, 150)}\n{'':23}why: {cut(reason, 140)}")
    print("\nMODEL CALLS")
    for i, agent, model, reason, ok, tokens, cost, seconds in calls(trace):
        print(f"{i:>3} {agent:<10} {model[:20]:<21}{tokens:>6} tokens  ${cost:.5f}  {seconds:>5.1f} s  {cut(ok, 80)}")


def write_faults():
    out = ["# The four faults: how each one was caught and fixed", "",
           "Written by `python show_trace.py --faults` from the saved runs. The steps come from `state.json` and the model calls "
           "from `trace.jsonl` in the folder of each run. The agents are never told that something was broken."]
    for name, what in FAULTS.items():
        folder = Path("runs") / f"fault_{name}"
        state, trace = load(folder)
        failed = [c for c in calls(trace) if c[4] != "ok"]
        out += ["", f"## {name}", "", f"{what} Run: [`{folder.as_posix()}`]({folder.as_posix()})", "",
                f"> {state['prompt']}", ""]
        if name == "missing":
            out += ["Steps 1 and 2 do not mention mushroom_3, because the fault also removes it from the history that the agents read. "
                    "Otherwise the history would give the answer away.", ""]
            out += ["| Before the repair (`vision_1.png`) | After the repair (`vision_2.png`) |", "|---|---|",
                    f"| ![two mushrooms]({folder.as_posix()}/vision_1.png) | ![three mushrooms]({folder.as_posix()}/vision_2.png) |", ""]
        if failed:
            out += ["| Model call | Agent | Result |", "|---|---|---|"]
            out += [f"| {i} | {agent} | {'**' + cut(ok, 120) + '**' if ok != 'ok' else '**ok**, the run goes on'} |"
                    for i, agent, _, _, ok, *_ in list(calls(trace))[:len(failed) + 1]] + [""]
        out += ["| Step | Agent | What happened | |", "|---|---|---|---|"]
        for number, agent, _, result, mark in steps(state):
            strong = "**" if mark else ""
            out.append(f"| {number} | {strong}{agent}{strong} | {cut(result, 230)} | {strong}{mark.lower()}{strong} |")
        out += ["", "<details><summary>Every model call of this run</summary>", "",
                "| | Agent | Model | Reason | Result | Tokens | Cost | Time |", "|---|---|---|---|---|---|---|---|"]
        out += [f"| {i} | {agent} | {model} | {cut(reason, 110)} | {cut(ok, 90)} | {tokens:,} | ${cost:.5f} | {seconds:.1f} s |"
                for i, agent, model, reason, ok, tokens, cost, seconds in calls(trace)]
        out += ["", "</details>"]
    Path("FAULTS.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("Wrote FAULTS.md")


if __name__ == "__main__":
    if sys.argv[1:] == ["--faults"]:
        write_faults()
    elif len(sys.argv) == 2:
        show(sys.argv[1])
    else:
        sys.exit(__doc__)
