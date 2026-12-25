"""The agents the supervisor can send work to.

Each one takes the shared state (a dictionary saved as state.json), does one job
and returns one sentence saying what happened. Builder and checker are plain code.
"""
import base64
import copy
import json
from pathlib import Path

import config
import faults
import sandbox
import shapes
from checks import check_closed, check_holes, check_one_piece, check_wall, to_trimesh
from planner import SYSTEM, make_plan, read_json, review
from render import scene_sheet
from scene import build_objects, check_scene, load_objects


def ask_json(llm, model, messages, agent, reason, max_tokens=6000, tries=2):
    """Call a model and read its reply as a JSON object, with one second chance."""
    for attempt in range(tries):
        reply = llm.chat(model, messages, agent=agent, reason=reason, max_tokens=max_tokens)
        try:
            data = read_json(reply)
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
        reason = "the last reply was not valid JSON"
    raise ValueError(f"{agent} did not reply with valid JSON")


def brief(plan):
    """The plan in a short form for prompts."""
    keys = ("name", "shape", "args", "size", "holes", "rests_on", "inside", "x", "y", "turn", "describe", "organic")
    return json.dumps([{k: o.get(k) for k in keys if k in o} for o in plan["objects"]])


# ---------- agents ----------

def planner(state, llm, folder, instruction):
    plan, _, errors = make_plan(llm, state["prompt"], log=lambda m: print("   ", m))
    state["plan"], state["issues"] = plan, []
    state["checked"] = state["seen"] = state["audited"] = False
    names = ", ".join(o["name"] for o in plan["objects"])
    return f"Planned {len(plan['objects'])} objects: {names}. " + (
        f"{len(errors)} layout problem(s) remain." if errors else "Layout is valid.")


MODEL_PROMPT = """Write code for one small 3D-printable object.

Object: {name}: {describe}
It belongs to this scene: "{prompt}"
Size: {width} wide (x), {depth} deep (y), {height} high (z) mm. Your result is scaled to exactly
this size, so build it close to these proportions. The front faces the viewer, towards -y.

{guide}

Rules:
- Store the finished solid in a variable called result.
- It must be ONE connected solid. Let parts overlap by at least 0.5 mm; touching is not enough.
- Every wall, rod and plate must be at least 1.5 mm thick.
- Give it a flat bottom to stand on.
- The shape must be recognisable without colour, so make its typical parts clear.
Reply with only the code in one ```python block."""


def read_code(reply):
    if "```" not in reply:
        return reply.strip()
    body = reply.split("```")[1]
    return body.split("\n", 1)[1].strip() if body[:6].lower().startswith("python") else body.strip()


def shape_problems(o, code):
    """Problems of one written shape at its final size."""
    mesh = to_trimesh(shapes.build_shape({**o, "code": code}))
    tests = [check_closed(mesh, o["name"]), check_one_piece(mesh, o["name"])]
    if not shapes.is_organic(o):
        tests.append(check_wall(mesh, o["name"]))
    if o.get("holes") is not None:
        tests.append(check_holes(mesh, o["name"], o["holes"]))
    return [f"{t['check']}: measured {t['measured']}, needed {t['limit']}" for t in tests if not t["passed"]]


def modeller(state, llm, folder, instruction, attempts=3):
    """Writes code for custom objects. The code runs in the sandbox."""
    done = []
    for o in state["plan"]["objects"]:
        if o["shape"] != "custom" or o.get("code"):
            continue
        messages = [{"role": "user", "content": MODEL_PROMPT.format(
            name=o["name"], describe=o["describe"], prompt=state["prompt"], guide=sandbox.GUIDE, **o["args"])}]
        best, reason = None, f"write the shape of {o['name']}"
        for attempt in range(1, attempts + 1):
            reply = llm.chat(config.CODER, messages, agent="modeller", reason=reason, max_tokens=5000)
            code = read_code(reply)
            try:
                sandbox.run_code(code, Path(folder) / "jobs" / f"{o['name']}_{attempt}")
                errors = shape_problems(o, code)
                if best is None or len(errors) < best[0]:
                    best = (len(errors), code)
            except (sandbox.SandboxError, RuntimeError, ZeroDivisionError) as exc:
                errors = [str(exc)]
            if not errors:
                break
            reason = f"repair {o['name']}: {errors[0][:120]}"
            messages = messages[:1] + [{"role": "assistant", "content": reply or "(empty)"}, {
                "role": "user", "content": "Problems:\n- " + "\n- ".join(errors) + "\nReply with the full corrected code."}]
        if best is None:
            raise ValueError(f"no working code for {o['name']} after {attempts} attempts: {errors[0]}")
        o["code"] = best[1]
        done.append(f"{o['name']} (attempt {attempt}{', still has problems: ' + '; '.join(errors) if errors else ''})")
    state["checked"] = state["seen"] = False
    return "Wrote " + ", ".join(done)


def builder(state, llm, folder, instruction):
    names = build_objects(state["plan"], folder, state["built"])
    if names:
        state["checked"] = state["seen"] = False
    note = faults.after_build(state, folder)
    kept = len(state["plan"]["objects"]) - len(names)
    return f"Built {', '.join(names) or 'nothing'}; {kept} object(s) left untouched." + note


def checker(state, llm, folder, instruction):
    results, damaged = check_scene(state["plan"], folder)
    state["results"], state["checked"] = results, True
    for name in damaged:
        state["built"].pop(name, None)  # makes the builder do this one again
    failed = [r for r in results if not r["passed"]]
    text = f"{len(results) - len(failed)} of {len(results)} checks passed."
    if failed:
        text += " Failed: " + "; ".join(f"{r['check']} on {r['target']} ({r['measured']})" for r in failed)
    if damaged:
        text += f" The saved file of {', '.join(damaged)} does not match the plan and must be built again."
    return text


VISION_PROMPT = """You inspect pictures of a small 3D model. The person asked for:
"{prompt}"

The picture shows the same model from several sides. In the front view, left is the left
of the scene, and objects "in front" are nearer to you. Colours only tell objects apart:
{legend}
Notes about deliberate changes: {notes}

Code has already measured sizes, gaps, overlaps and wall thickness, so do not judge those.
Shapes are simple and stylised on purpose. Report only clear mistakes a person would notice:
- something the person asked for is missing, or the count is wrong
- an object cannot be recognised as what it should be
- an object is in the wrong place (left, right, beside, in front, on top) or faces the wrong way
- sizes look absurd next to each other

First count what you see. Then reply with one JSON object only:
{{"seen": {{"thing": count}}, "issues": [{{"object": "name", "problem": "what is wrong", "fix": "what to change"}}]}}
Use an empty issues list if the scene is right."""


def vision(state, llm, folder, instruction):
    state["looks"] += 1
    meshes = load_objects(state["plan"], folder)
    path = Path(folder) / f"vision_{state['looks']}.png"
    legend = scene_sheet(meshes, path, cutaway=any(o.get("inside") for o in state["plan"]["objects"]))
    text = VISION_PROMPT.format(prompt=state["prompt"], notes=state["plan"]["notes"] or "none",
                                legend=", ".join(f"{n} is {c}" for n, c in legend.items()))
    image = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()
    data = ask_json(llm, config.VISION, [{"role": "user", "content": [
        {"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": image}}]}],
        "vision", instruction or "look at the scene")
    found = [i for i in data.get("issues") or [] if isinstance(i, dict) and i.get("problem")]
    state["issues"] = [i for i in state["issues"] if i["from"] != "vision"] + [
        {"from": "vision", "object": str(i.get("object")), "problem": str(i["problem"]),
         "fix": str(i.get("fix", ""))} for i in found if str(i["problem"]) not in state["dismissed"]]
    state["seen"] = True
    new = [i["problem"] for i in state["issues"] if i["from"] == "vision"]
    return f"Looked at {path.name}. Saw {data.get('seen')}. " + (
        f"{len(new)} issue(s): {'; '.join(new)}" if new else "No issues.")


AUDIT_PROMPT = """Compare a request with a list of objects. The list may be wrong or incomplete.
Request: "{prompt}"
Objects: {objects}

Write down every separate thing the request asks for and how many. Read this from the request,
not from the list. Parts of a thing (steps, legs, shelves, towers, a hole) are not separate things.
For each thing, give the names from the list that match it.
Reply with one JSON object only:
{{"needed": [{{"thing": "mug", "count": 2, "matched": ["mug_1", "mug_2"]}}]}}"""


def auditor(state, llm, folder, instruction):
    """Reads the original prompt again, so it can notice things the plan has lost."""
    objects = [{"name": o["name"], "shape": o["shape"]} for o in state["plan"]["objects"]]
    data = ask_json(llm, config.FAST, [{"role": "user", "content": AUDIT_PROMPT.format(
        prompt=state["prompt"], objects=json.dumps(objects))}],
        "auditor", instruction or "compare the plan with the original prompt")
    names, found = {o["name"] for o in objects}, []
    for need in data.get("needed") or []:
        try:
            count, matched = int(need["count"]), set(map(str, need.get("matched") or [])) & names
        except (KeyError, TypeError, ValueError):
            continue
        if len(matched) < count:
            found.append({"from": "auditor", "object": str(need.get("thing")),
                          "problem": f"the prompt asks for {count} x {need.get('thing')} but the plan has {len(matched)}",
                          "fix": f"add {count - len(matched)} more"})
    state["issues"] = [i for i in state["issues"] if i["from"] != "auditor"] + [
        i for i in found if i["problem"] not in state["dismissed"]]
    state["audited"] = True
    return "; ".join(i["problem"] for i in found) or "Everything in the prompt is in the plan."


FIX_PROMPT = """You are now repairing an existing plan. Request: "{prompt}"

Current plan: {plan}

Problems to solve:
{problems}
{instruction}
Change as little as possible. Objects you do not mention stay exactly as they are.
If an object moves, also move whatever rests on it. If a size the request states has changed,
update "size" too. If a custom object looks wrong, give it a better "describe" and it will be
modelled again. You may dismiss a problem reported by "vision" if it is clearly mistaken,
but never one from code, auditor or user.
Reply with one JSON object only:
{{"change": [{{"name": "sofa", "set": {{"x": 10, "args": {{"width": 60}}}}}}],
 "add": [full object entries], "remove": ["name"],
 "dismiss": [{{"problem": number, "why": "reason"}}], "note": "one sentence on what you changed"}}
Inside "args", give only the values that change."""


def open_problems(state):
    """Everything still wrong that a change of plan could solve."""
    out = [{"from": "code", "problem": f"{r['check']} failed on {r['target']}: measured {r['measured']}, "
                                       f"needed {r['limit']}"}
           for r in state["results"] if not r["passed"]] if state["checked"] else []
    return out + state["issues"]


def apply_fix(plan, fix):
    plan = copy.deepcopy(plan)
    by_name = {o["name"]: o for o in plan["objects"]}
    for c in fix.get("change") or []:
        o = by_name.get(c.get("name"))
        if o is None:
            raise ValueError(f"there is no object called '{c.get('name')}'")
        new = dict(c.get("set") or {})
        if isinstance(new.get("args"), dict) and new.get("shape", o["shape"]) == o["shape"]:
            new["args"] = {**o["args"], **new["args"]}
        new.pop("name", None)
        if "describe" in new or new.get("shape", o["shape"]) != o["shape"]:
            o.pop("code", None)  # the shape must be written again
        o.update(new)
    gone = set(fix.get("remove") or [])
    plan["objects"] = [o for o in plan["objects"] if o["name"] not in gone] + list(fix.get("add") or [])
    return plan


def fixer(state, llm, folder, instruction, attempts=3):
    problems = open_problems(state)
    listing = "\n".join(f"{i}. [{p['from']}] {p['problem']}" + (f" Suggestion: {p['fix']}" if p.get("fix") else "")
                        for i, p in enumerate(problems, 1))
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": FIX_PROMPT.format(
        prompt=state["prompt"], plan=brief(state["plan"]), problems=listing,
        instruction=f"Supervisor says: {instruction}\n" if instruction else "")}]
    reason, errors = instruction or "repair the plan", []
    for _ in range(attempts):
        reply = llm.chat(config.FAST, messages, agent="fixer", reason=reason[:200], max_tokens=6000)
        fix, changes = {}, []
        try:
            fix = read_json(reply)
            plan = apply_fix(state["plan"], fix)
            errors, _, changes = review(plan)
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            errors = [f"The reply could not be used: {exc}"]
        if not errors:
            break
        messages = messages[:2] + [{"role": "assistant", "content": reply or "(empty)"},
                                   {"role": "user", "content": "That change causes problems:\n- " + "\n- ".join(errors)
                                    + "\nReply with a corrected JSON object that replaces your last one."}]
        reason = f"the repair caused a problem: {errors[0][:120]}"
    if errors:
        return "The repair was rejected and nothing changed: " + "; ".join(errors)

    dropped = set()
    for d in fix.get("dismiss") or []:
        n = d.get("problem") if isinstance(d, dict) else None
        if isinstance(n, int) and 1 <= n <= len(problems) and problems[n - 1]["from"] == "vision":
            dropped.add(problems[n - 1]["problem"])
    state["dismissed"] += sorted(dropped)
    before = {o["name"]: o for o in state["plan"]["objects"]}
    after = {o["name"]: o for o in plan["objects"]}
    touched = sorted(n for n in before.keys() | after.keys() if before.get(n) != after.get(n))
    if not touched:
        state["issues"] = [i for i in state["issues"] if i["problem"] not in dropped]
        return f"Changed nothing. Dismissed {len(dropped)} vision issue(s): {'; '.join(dropped)}"
    note = str(fix.get("note") or f"Changed {', '.join(touched)}")
    if any(i["from"] == "user" for i in state["issues"]):
        plan["notes"].append(f"EDIT: {note}")
    plan["notes"] += changes
    state["plan"], state["issues"] = plan, []
    state["checked"] = state["seen"] = state["audited"] = False
    return f"{note} (changed: {', '.join(touched)}; dismissed {len(dropped)})"


AGENTS = {
    "modeller": (modeller, "writes the shape of custom objects as code, which runs in a sandbox"),
    "planner": (planner, "writes a complete new plan from the prompt. Starts over, so use it only when there is no plan"),
    "builder": (builder, "builds the objects waiting to be built and leaves the others alone. Free"),
    "checker": (checker, "measures the built files with code and joins them into scene.stl. Free"),
    "vision": (vision, "looks at rendered pictures and reports what looks wrong"),
    "auditor": (auditor, "compares the plan with the original prompt to find missing things"),
    "fixer": (fixer, "changes only the plan entries that cause the open problems"),
}
