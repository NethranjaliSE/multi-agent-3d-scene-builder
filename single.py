"""Setup 3 of the comparison: one Qwen model with all the tools and no supervisor.

It is one long conversation. The same model plans, writes shapes, looks at pictures and
decides what to do next. It uses the same code, checks and limits as the full system.
"""
import base64
import json
import time
from pathlib import Path

import config
import edits
import sandbox
from agents import KEEP_THE_REST, MODEL_PROMPT, apply_fix, brief, builder, checker, edit_facts, places, shape_problems, turned, twins
from llm import BudgetExceeded
from planner import PLAN_RULES, add_changes, add_impossible, read_json, review
from render import scene_sheet
from scene import load_objects, pending, unwritten
from supervisor import finish, keep_best, save_state

SYSTEM = f"""You build small 3D-printable scenes from a request, alone, with tools.
In every reply, use exactly one tool. Reply with one JSON object only:
{{"tool": "name", "reason": "why", "input": {{...}}}}

Tools:
- plan: input is a complete plan, as described below. Replaces any earlier plan
- change: input is {{"change": [{{"name": "sofa", "set": {{"x": 10, "args": {{"width": 60}}}}}}], "add": [full object
  entries], "remove": ["name"]}}. Objects you do not mention stay as they are
- shape: input is {{"name": "boat", "code": "..."}}. Writes the code of one custom object, in the language below.
  Other objects with the same describe and args get it too
- build: builds everything that is new, changed or damaged. Input is {{}}
- check: measures the built files with code and joins them into scene.stl. Input is {{}}
- look: shows you pictures of the built scene. Compare them with the request. Input is {{}}
- finish: ends the run. Only when the files are built and checked, no check fails, and the scene
  shows everything the request asks for. Input is {{}}

HOW TO PLAN
{PLAN_RULES}

HOW TO WRITE A CUSTOM SHAPE
{sandbox.GUIDE}
The size in args is what the result is scaled to.
{MODEL_PROMPT.split("Rules:")[1].split("Reply with only")[0]}"""


# ---------- tools ----------

def judge(state, plan):
    """The same review as in the full system: numbers of the prompt, contradictions, and edits that change too much."""
    original, strict = (state["original"] if state["edit"] else None), state["edit_refusals"] < 3
    errors, solids, changes = review(plan, state["prompt"], original, strict)
    if any(e.startswith("NOT ASKED FOR") for e in errors):
        state["edit_refusals"] += 1
        raise ValueError("the change was refused:\n- " + "\n- ".join(errors))
    if solids is None:
        raise ValueError("the plan was refused:\n- " + "\n- ".join(errors))
    if original and not strict:
        extra = [e.replace("NOT ASKED FOR", "NOT ASKED FOR, BUT CHANGED") for e in edits.not_asked_for(state["edit"], original, plan)]
        plan["notes"] = [n for n in plan.get("notes") or [] if not str(n).startswith("NOT ASKED FOR")] + extra
    return errors, changes


def use_plan(state, folder, data):
    errors, changes = judge(state, data)
    data["notes"] = [str(n) for n in data.get("notes") or []] if isinstance(data.get("notes"), list) else []
    add_impossible(data)
    return accept(state, data, errors, changes)


def use_change(state, folder, data):
    plan = apply_fix(state["plan"], data)
    errors, changes = judge(state, plan)
    return accept(state, plan, errors, changes)


def accept(state, plan, errors, changes):
    add_changes(plan, changes)
    state["plan"], state["checked"] = plan, False
    text = "Plan saved: " + ", ".join(o["name"] for o in plan["objects"]) + "."
    if errors:
        text += " It has layout problems:\n- " + "\n- ".join(errors)
    if changes:
        text += " Code solved a contradiction and reported it: " + " ".join(changes)
    return text


def use_shape(state, folder, data):
    o = next((o for o in state["plan"]["objects"] if o["name"] == data.get("name")), None)
    if o is None or o["shape"] != "custom":
        raise ValueError("that is not a custom object in the plan")
    jobs = Path(folder) / "jobs"
    number = len(list(jobs.glob(f"{o['name']}_*"))) + 1 if jobs.exists() else 1
    code = str(data.get("code") or "")
    raw = sandbox.run_code(code, jobs / f"{o['name']}_{number}")
    problems = shape_problems(o, code, raw)
    before = o.get("code")
    for t in [o, *twins(state["plan"], o)]:  # as in the full system, equal things are written once
        if t is o or t.get("code") in (None, before):
            t["code"] = code
    state["checked"] = False
    return f"Shape of {o['name']} saved." + ("" if not problems else " It has problems:\n- " + "\n- ".join(problems))


def use_build(state, folder, data):
    if unwritten(state["plan"]):
        raise ValueError(f"write the shape of {', '.join(unwritten(state['plan']))} first")
    return builder(state, None, folder, "")


def use_check(state, folder, data):
    waiting = pending(state["plan"], state["built"])
    if waiting:
        raise ValueError(f"build {', '.join(waiting)} first")
    text = checker(state, None, folder, "")
    keep_best(state, folder)
    if state["edit"]:  # the same measurements that the auditor gets in the full system
        text += " Measured change, before -> now:\n" + edit_facts(state)
    return text


def use_look(state, folder, data):
    if pending(state["plan"], state["built"]):
        raise ValueError("build everything first")
    if state["looks"] >= config.MAX_LOOKS:
        raise ValueError("no looks left")
    state["looks"] += 1
    meshes = load_objects(state["plan"], folder)
    path = Path(folder) / f"vision_{state['looks']}.png"
    legend = scene_sheet(meshes, path, cutaway=any(o.get("inside") for o in state["plan"]["objects"]))
    state["picture"] = path.name
    return ("Here is the scene from several sides. Colours only tell objects apart: "
            + ", ".join(f"{n} is {c}" for n, c in legend.items()) + f". Measured positions: {places(meshes)}{turned(state['plan'])}")


def use_finish(state, folder, data):
    if not state["checked"] or pending(state["plan"], state["built"]):
        raise ValueError("the current files are not built and checked yet")
    if any(not r["passed"] for r in state["results"]):
        raise ValueError("checks are failing")
    state["status"] = "finished"
    return "The run is complete."


TOOLS = {"plan": use_plan, "change": use_change, "shape": use_shape, "build": use_build,
         "check": use_check, "look": use_look, "finish": use_finish}


# ---------- the run ----------

def with_pictures(chat, folder):
    """Messages as the API wants them. Only the newest picture is sent again."""
    last = max((i for i, m in enumerate(chat) if m.get("picture")), default=None)
    out = []
    for i, m in enumerate(chat):
        content = m["content"]
        if i == last:
            data = base64.b64encode((Path(folder) / m["picture"]).read_bytes()).decode()
            content = [{"type": "text", "text": content},
                       {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}]
        out.append({"role": m["role"], "content": content})
    return out


def forget(chat, name):
    """Take an object that a fault removed out of the conversation too. In the full system no agent
    remembers the old plan, so the single model may not either. It must notice from the request."""
    for m in chat[2:]:
        if name not in m["content"]:
            continue
        try:
            data = read_json(m["content"])
            for part in (data.get("input") or {}, ):
                for key in ("objects", "add"):
                    if isinstance(part.get(key), list):
                        part[key] = [o for o in part[key] if not (isinstance(o, dict) and o.get("name") == name)]
            m["content"] = json.dumps(data)
        except (ValueError, AttributeError):
            pass
        m["content"] = m["content"].replace(f", {name}", "").replace(f"{name}, ", "").replace(name, "")


def run(state, llm, folder, log=print):
    folder = Path(folder)
    if state["edit"] and "chat" not in state:
        state["issues"] = []  # the request is in the conversation instead
        state["chat"] = [{"role": "system", "content": SYSTEM}, {"role": "user", "content":
                         f"This is a finished scene. Request: {state['prompt']}\n\nCurrent plan, already built: "
                         f"{brief(state['plan'])}\n\nMake only the change that was asked for last, and make it once. "
                         + KEEP_THE_REST}]
    chat = state.setdefault("chat", [{"role": "system", "content": SYSTEM},
                                     {"role": "user", "content": f"Request: {state['prompt']}"}])
    stop = None
    while state["status"] == "running":
        if state["step"] >= config.MAX_STEPS:
            stop = f"reached the limit of {config.MAX_STEPS} steps"
            break
        if state["errors_in_a_row"] >= 6:
            stop = "six steps in a row failed"
            break
        start, tool, reason = time.time(), "none", ""
        state["picture"] = None
        try:
            last = state["history"][-1] if state["history"] else None
            reply = llm.chat(config.FAST, with_pictures(chat, folder), agent="single", max_tokens=16000,
                             reason=f"after {last['agent']}: {last['result'][:120]}" if last else "start the scene")
            chat.append({"role": "assistant", "content": reply or "(empty)"})
            data = read_json(reply)
            tool, reason = str(data.get("tool", "")).strip().lower(), str(data.get("reason", ""))
            log(f"[{state['step'] + 1}] {tool}: {reason}")
            if tool not in TOOLS:
                raise ValueError(f"there is no tool '{tool}'. Use one of {', '.join(TOOLS)}")
            if tool != "plan" and not state["plan"]:
                raise ValueError("there is no plan yet")
            inputs = data.get("input")
            before = {o["name"] for o in state["plan"]["objects"]} if state["plan"] else set()
            outcome = TOOLS[tool](state, folder, inputs if isinstance(inputs, dict) else {})
            if tool == "build":
                for lost in before - {o["name"] for o in state["plan"]["objects"]}:
                    forget(chat, lost)
            state["errors_in_a_row"] = 0
        except BudgetExceeded as exc:
            stop = str(exc)
            break
        except Exception as exc:  # tell the model and let it try again
            state["errors_in_a_row"] += 1
            outcome = f"ERROR: {exc}"
        log(f"    {outcome}")
        state["step"] += 1
        note = {"role": "user", "content": f"{outcome}\n({config.MAX_STEPS - state['step']} steps left)"}
        if state["picture"]:
            note["picture"] = state["picture"]
        chat.append(note)
        state["history"].append({"step": state["step"], "agent": tool, "reason": reason, "instruction": "",
                                 "result": outcome, "seconds": round(time.time() - start, 2)})
        save_state(state, folder)
    if stop:
        state["status"], state["stop_reason"] = "stopped", stop
        log(f"LIMIT: {stop}. Returning the best scene so far.")
    return finish(state, llm, folder)
