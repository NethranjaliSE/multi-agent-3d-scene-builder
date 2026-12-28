"""The supervisor: a Qwen model that chooses which agent works next, and why.

It may choose several steps in one answer. The rest of its list is dropped as soon as something
unexpected happens, and then it is asked again. Code never sets the order. It refuses moves that are
impossible or pointless, keeps the limits, and takes over a single step only if the supervisor cannot answer.
"""
import copy
import json
import os
import shutil
import time
from pathlib import Path

import config
import measures
from agents import AGENTS, ask_json, complaints, open_problems
from llm import BudgetExceeded, LLMError
from render import VIEWS, render
from scene import pending, unwritten
from team import together

MAX_PLANNED = 5  # steps the supervisor may choose in one answer

PROMPT = """You are the supervisor of a team that turns a request into a 3D scene.
Choose which agents work next, and why.

Agents:
{agents}
- finish: ends the run. Only when everything is built, all checks pass and no problem is open

Request: "{prompt}"

State now:
{status}

What happened so far:
{history}

Possible right now: {possible}
Reply with one JSON object only:
{{"steps": [{{"agent": "name", "reason": "why this agent now", "instruction": "what it should focus on, or empty"}}]}}
Give 1 to {most} steps, in order. The first one must be possible right now. Add the steps that will clearly follow if
all goes well, so you are asked less often: after a plan or a repair the changed files must be built, then checked, and a
new version must be looked at by vision and compared by the auditor before you can finish. Vision and auditor directly
after each other work at the same time. If anything unexpected happens, your later steps are dropped and you choose again."""


def new_state(prompt, fault=None, use_vision=True):
    return {"prompt": prompt, "fault": fault, "fault_done": False, "use_vision": use_vision,
            "plan": None, "built": {}, "results": [], "issues": [], "dismissed": [],
            "checked": False, "seen": False, "audited": False, "looks": 0,
            "weak": {}, "retries": {}, "checks_run": 0, "edit": None, "original": None,
            "second_opinions": 0, "not_rechecked": [], "setup": "full", "damaged": [], "queue": [],
            "edit_refusals": 0, "rejected": 0, "last_rejection": "", "version": config.VERSION,
            "step": 0, "errors_in_a_row": 0, "refused_in_a_row": 0, "rounds": 0,
            "history": [], "best": None, "status": "running"}


def save_state(state, folder):
    """Write to a second file first, so a crash cannot leave half a state."""
    temp = Path(folder) / "state.tmp"
    temp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    for _ in range(20):
        try:
            return os.replace(temp, Path(folder) / "state.json")
        except PermissionError:  # Windows: a virus scanner or editor holds the file
            time.sleep(0.1)
    raise RuntimeError("state.json is locked by another program")


def load_state(folder):
    state = json.loads((Path(folder) / "state.json").read_text(encoding="utf-8"))
    return {**new_state(state["prompt"]), "version": 1, **state}  # runs saved by an older version lack some fields


# ---------- what is allowed ----------

def vision_possible(state):
    return state["use_vision"] and state["looks"] < config.MAX_LOOKS


def can_retry(state):
    """Custom shapes with known defects that the modeller may still repair."""
    return [n for n in state["weak"] if state["retries"].get(n, 0) < config.MAX_RETRIES]


def refusal(state, agent):
    """Say why a choice is not possible now, or return None if it is fine."""
    if agent != "finish" and agent not in AGENTS:
        return f"there is no agent called '{agent}'"
    if agent == "planner":
        return "there is already a plan; use fixer to change it" if state["plan"] else None
    if not state["plan"]:
        return "there is no plan yet"
    waiting = pending(state["plan"], state["built"])
    failed = [r for r in state["results"] if not r["passed"]]
    if agent == "modeller":
        if unwritten(state["plan"]) or can_retry(state) or complaints(state):
            return None
        return ("the modeller has already retried this shape; use fixer to describe it more simply"
                if state["weak"] else "no custom object needs its shape written or repaired")
    if agent in ("builder", "checker", "vision") and unwritten(state["plan"]):
        return f"the modeller must first write the shape of {', '.join(unwritten(state['plan']))}"
    if agent == "builder":
        return None if waiting else "every object is already built"
    if agent == "auditor":
        return "the auditor already compared this plan" if state["audited"] else None
    if agent == "fixer":
        if not open_problems(state):
            return "there is no open problem to fix"
        if state["checked"] and failed and waiting and not state["issues"]:
            return f"the plan is right but {', '.join(waiting)} must be built again"
        return None
    if waiting:
        return f"these objects are not built yet: {', '.join(waiting)}"
    if agent == "checker":
        return "these files are already checked" if state["checked"] else None
    if agent == "vision":
        if not state["use_vision"]:
            return "vision is turned off for this run"
        if state["seen"]:
            return "vision already looked at this version"
        return None if vision_possible(state) else "vision has used all its looks"
    missing = [text for text, bad in (
        ("the files are not checked", not state["checked"]), ("checks are failing", failed),
        ("problems are open", state["issues"]), ("the auditor has not compared the plan", not state["audited"]),
        ("vision has not looked at this version", vision_possible(state) and not state["seen"])) if bad]
    return "; ".join(missing) or None


def possible(state):
    return [a for a in [*AGENTS, "finish"] if refusal(state, a) is None]


def fallback(state):
    """A safe next step, used only when the supervisor cannot give one."""
    order = ["planner", "fixer", "modeller", "builder", "checker", "auditor", "vision", "finish"]
    return next((a for a in order if a != "vision" or vision_possible(state)
                 if refusal(state, a) is None), "finish")


def describe(state):
    if not state["plan"]:
        return "- plan: none"
    waiting = pending(state["plan"], state["built"])
    failed = [r for r in state["results"] if not r["passed"]]
    checks = "not run on the current files" if not state["checked"] else (
        f"{len(failed)} failing" if failed else "all pass")
    vision = "turned off" if not state["use_vision"] else "done for this version" if state["seen"] else (
        "not done for this version" if vision_possible(state) else "no looks left")
    lines = [f"- plan: {', '.join(o['name'] for o in state['plan']['objects'])}",
             f"- custom shapes to be written: {', '.join(unwritten(state['plan'])) or 'none'}",
             f"- custom shapes with defects: " + ("; ".join(
                 f"{n} ({'modeller can repair it' if n in can_retry(state) else 'modeller has retried enough, simplify it with fixer'})"
                 for n in state["weak"]) or "none"),
             f"- waiting to be built: {', '.join(waiting) or 'nothing'}",
             f"- damaged files: " + (f"{', '.join(state['damaged'])}. The plan is right, only the file is broken: builder makes "
                                     "it again" if state["damaged"] else "none"), f"- checks: {checks}",
             f"- auditor: {'done for this plan' if state['audited'] else 'not done for this plan'}",
             f"- vision: {vision}", "- open problems:"]
    lines += [f"  - [{p['from']}] {p['problem']}" for p in open_problems(state)] or ["  - none"]
    for name in complaints(state):
        lines.append(f"- vision says the shape of {name} looks wrong: modeller can repair the shape itself, "
                     "fixer can change its size, place or direction")
    if state["edit"]:
        lines.append(f"- this run edits a finished scene. Requested change: {state['edit']}")
    lines.append(f"- steps left: {config.MAX_STEPS - state['step']}")
    return "\n".join(lines)


def choose(state, llm):
    """The next step: the first of the steps already chosen, or a new answer of the supervisor.
    Returns (agent, reason, instruction)."""
    while state["queue"]:
        step = state["queue"].pop(0)
        if refusal(state, step[0]) is None:
            return tuple(step)
        state["queue"] = []  # things went differently than the supervisor expected
    if state["refused_in_a_row"] >= 2:
        return fallback(state), "FALLBACK: the supervisor made two impossible choices in a row", ""
    history = "\n".join(f"{h['step']}. {h['agent']}: {h['result'][:400]}" for h in state["history"][-8:])
    text = PROMPT.format(prompt=state["prompt"], status=describe(state), history=history or "nothing yet",
                         possible=", ".join(possible(state)), most=MAX_PLANNED,
                         agents="\n".join(f"- {n}: {d}" for n, (_, d) in AGENTS.items()
                                          if n != "vision" or state["use_vision"]))
    try:
        data = ask_json(llm, config.FAST, [{"role": "user", "content": text}],
                        "supervisor", f"choose the steps from {state['step'] + 1}", max_tokens=3000)
        steps = data.get("steps") if isinstance(data.get("steps"), list) else [data]
        steps = [[str(s.get("agent", "")).strip().lower(), str(s.get("reason") or "no reason given"), str(s.get("instruction") or "")]
                 for s in steps if isinstance(s, dict)][:MAX_PLANNED]
        if not steps:
            raise ValueError("the supervisor gave no step")
        state["queue"] = steps[1:]
        return tuple(steps[0])
    except (LLMError, ValueError) as exc:
        return fallback(state), f"FALLBACK: the supervisor could not answer ({exc})", ""


def as_expected(state, agent):
    """Whether the steps the supervisor already chose may go on after this one."""
    if agent == "checker" and any(not r["passed"] for r in state["results"]):
        return False
    if agent in ("vision", "auditor", "modeller") and (state["issues"] or state["weak"]):
        return False
    return True


# ---------- the run ----------

def keep_best(state, folder):
    """Remember the scene with the fewest failed checks. Newer wins a tie."""
    failed = sum(not r["passed"] for r in state["results"])
    if (Path(folder) / "scene.stl").exists() and (state["best"] is None or failed <= state["best"]["failed"]):
        best = Path(folder) / "best"
        shutil.rmtree(best, ignore_errors=True)
        best.mkdir(exist_ok=True)
        for name in ("scene.stl", "plan.json", "checks.json"):
            shutil.copy(Path(folder) / name, best / name)
        shutil.copytree(Path(folder) / "objects", best / "objects", dirs_exist_ok=True)
        state["best"] = {"failed": failed, "issues": [], "step": state["step"],
                         "plan": copy.deepcopy(state["plan"]), "results": state["results"]}


def rate_best(state):
    """Vision or the auditor has judged the current scene. Keep that with it, so
    a scene handed over at a limit is delivered with its known problems."""
    best = state["best"]
    if best and state["checked"] and best["plan"] == state["plan"]:
        best["issues"] = list(state["issues"])


def attempt(work):
    try:
        return work(), None
    except Exception as exc:
        return None, exc


def run(state, llm, folder, log=print):
    """Work until the supervisor finishes or a limit is reached."""
    folder = Path(folder)
    stop = None
    while state["status"] == "running":
        if state["step"] >= config.MAX_STEPS:
            stop = f"reached the limit of {config.MAX_STEPS} steps"
            break
        if state["errors_in_a_row"] >= 3:
            stop = "three agents in a row failed"
            break
        if state["rejected"] >= config.MAX_REJECTED:
            stop = f"the last {state['rejected']} repairs could not be used"
            break
        start = time.time()
        try:
            chosen = [choose(state, llm)]
        except BudgetExceeded as exc:
            stop = str(exc)
            break
        why_not = refusal(state, chosen[0][0])
        pair = {chosen[0][0], *(q[0] for q in state["queue"][:1])}
        if (not why_not and pair == {"vision", "auditor"} and refusal(state, state["queue"][0][0]) is None
                and state["step"] + 1 < config.MAX_STEPS):
            chosen.append(tuple(state["queue"].pop(0)))  # neither changes the scene, so they work at the same time
        for i, (agent, reason, _) in enumerate(chosen, 1):
            log(f"[{state['step'] + i}] {agent}: {reason}" + (" (at the same time)" if i > 1 else ""))
        if why_not:
            state["refused_in_a_row"] += 1
            state["queue"] = []
            outcomes = [(f"REFUSED: {why_not}", None)]
        elif chosen[0][0] == "finish":
            state["status"], outcomes = "finished", [("The run is complete.", None)]
        else:
            state["refused_in_a_row"] = 0
            outcomes = together([lambda a=a, i=i: AGENTS[a][0](state, llm, folder, i) for a, _, i in chosen]) if len(chosen) > 1 else [
                attempt(lambda: AGENTS[chosen[0][0]][0](state, llm, folder, chosen[0][2]))]
        for (agent, reason, instruction), (outcome, error) in zip(chosen, outcomes):
            if isinstance(error, BudgetExceeded):
                stop = str(error)
                continue
            if isinstance(error, Exception):  # one broken step must not end the run
                state["errors_in_a_row"] += 1
                state["queue"], outcome = [], f"ERROR: {error}"
            elif error is not None:
                raise error
            elif agent in AGENTS and not why_not:
                state["errors_in_a_row"] = 0
                if agent == "checker":
                    keep_best(state, folder)
                elif agent in ("vision", "auditor"):
                    rate_best(state)
                if not as_expected(state, agent):
                    state["queue"] = []
            state["step"] += 1
            log(f"    {outcome}" if len(chosen) == 1 else f"    {agent}: {outcome}")
            # Steps done at the same time share the clock, so only the first one counts it.
            state["history"].append({"step": state["step"], "agent": agent, "reason": reason, "instruction": instruction,
                                     "result": outcome, "seconds": round(time.time() - start, 2)})
            start = time.time()
        save_state(state, folder)
        if stop:
            break
    if stop:
        state["status"], state["stop_reason"] = "stopped", stop
        log(f"LIMIT: {stop}. Returning the best scene so far.")
    return finish(state, llm, folder)


def finish(state, llm, folder):
    """Make sure the best scene is what gets delivered, then write the report."""
    state["rounds"] = max(0, state["checks_run"] - 1)  # times the scene was changed and measured again
    missing = unwritten(state["plan"]) if state["plan"] else []
    if state["plan"] and not state["checked"] and not (missing and state["best"]):
        try:  # building and checking are free, so do not leave them undone
            AGENTS["builder"][0](state, llm, folder, "")
            AGENTS["checker"][0](state, llm, folder, "")
            keep_best(state, folder)
        except Exception as exc:
            state["issues"].append({"from": "code", "problem": f"last version could not be built: {exc}"})
        state["issues"] += [{"from": "code", "problem": f"{n} is only a plain block, because its shape was never written"}
                            for n in missing]
    failed = [r for r in state["results"] if not r["passed"]]
    best = state["best"]
    if best and (not state["checked"] or len(failed) > best["failed"]):
        shutil.rmtree(folder / "objects", ignore_errors=True)
        shutil.copytree(folder / "best" / "objects", folder / "objects", dirs_exist_ok=True)
        for name in ("scene.stl", "plan.json", "checks.json"):
            shutil.copy(folder / "best" / name, folder / name)
        state["plan"], state["results"], state["checked"] = best["plan"], best["results"], True
        state["issues"] = best["issues"]
        failed = [r for r in state["results"] if not r["passed"]]
    if (folder / "scene.stl").exists():
        import trimesh
        scene = trimesh.load(folder / "scene.stl", force="mesh")
        for view in VIEWS:
            render(scene, folder / f"{view}.png", view)
    report = {"prompt": state["prompt"], "status": state["status"], "stop_reason": state.get("stop_reason"),
              "checks_passed": len(state["results"]) - len(failed), "checks_total": len(state["results"]),
              "still_failing": failed, "open_issues": state["issues"],
              "repaired_but_not_seen_again": state["not_rechecked"],
              "changes_and_notes": state["plan"]["notes"] if state["plan"] else [],
              "numbers_in_the_prompt": measures.proof(state["plan"].get("numbers") or [], state["plan"], state["results"])
              if state["plan"] else [],
              "version": state["version"], "setup": state["setup"], "seconds": round(sum(h["seconds"] for h in state["history"]), 1),
              "seconds_lost_to_api_errors": round(llm.seconds_lost(), 1),
              "fault_injected": state.get("fault_log") or state["fault"], "steps": state["step"],
              "revision_rounds": state["rounds"], "tokens": llm.tokens, "cost": round(llm.cost, 6)}
    (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    save_state(state, folder)
    return report
