"""Planner agent: a Qwen model writes the plan, and code tells it what is wrong."""
import inspect
import json

import config
import shapes
from scene import build_solids, check_format, check_layout, fix_contradictions

EXAMPLE = {
    "objects": [
        {"name": "base", "shape": "block", "args": {"width": 90, "depth": 60, "height": 3},
         "size": [90, 60, None], "holes": None, "rests_on": None, "inside": False, "x": 0, "y": 0, "turn": 0},
        {"name": "lamp", "shape": "floor_lamp", "args": {"diameter": 16, "height": 45},
         "size": [None, None, 45], "holes": None, "rests_on": "base", "inside": False, "x": -28, "y": 10, "turn": 0},
        {"name": "rabbit", "shape": "rabbit", "args": {"width": 30, "depth": 15, "height": 28},
         "size": None, "holes": None, "rests_on": "base", "inside": False, "x": 20, "y": -5, "turn": 0}],
    "notes": ["The prompt gives no rabbit size, so 28 mm tall was chosen."]}


def shape_list():
    lines = []
    for name, build in shapes.LIBRARY.items():
        doc = " ".join((build.__doc__ or "").split())
        lines.append(f"- {name}{inspect.signature(build)} {doc}")
    return "\n".join(lines)


PLAN_RULES = f"""All lengths are millimetres. The viewer looks along +y, so:
left = smaller x, right = larger x, in front = smaller y, behind = larger y.
x and y are the CENTRE of each object. Code works out the height, so never give z.

Shapes you can use (width is along x, depth along y, height is up):
{shape_list()}

Rules:
1. Use every size, count and position in the prompt exactly as written, even if they
   contradict each other. Code finds contradictions, fixes them and reports them, so do not
   mention them in notes. If only a width is given for a cube-like box, use it for all sides.
2. Put a size in "size" as [x, y, z] only if the prompt states it. Use null for the rest.
3. Set "holes" only if the prompt asks for an opening right through that object: a drilled
   hole, a hollow log, or an arch you can see through each count as 1. Otherwise use null.
4. Exactly one object has rests_on = null. If there are several objects and the prompt has no
   base, add a block named "base", 3 mm high, big enough for everything, and say so in notes.
   A prompt with one object, or one closed box with something inside, needs no base.
5. If the prompt gives a base size, objects may not go past its edges.
6. Objects standing side by side need clear space between them. Leave about 5 mm.
7. An object enclosed in a box: shape closed_box for the box, and for the object
   rests_on = the box and inside = true.
8. Make one entry per object, complete with its own parts. Never add a part of an object
   (handrail, tower, legs, sails, roof) as a separate entry. Two mugs are two entries: mug_1 and mug_2.
9. Choose sensible sizes that look right together when the prompt gives none. Make thin parts
   at least 1.5 mm thick.
10. If the list has no shape for something, use shape "custom" with args width, depth and height,
    and add "describe": one or two sentences saying what it looks like, which parts it has and
    which way it faces. Add "organic": true for animals, people and plants. Prefer the list when it fits.

Example for "a 45 mm floor lamp on the left and a rabbit on the right, on a 90 x 60 mm base":
{json.dumps(EXAMPLE)}"""


SYSTEM = "You plan small 3D-printable scenes. Reply with one JSON object and nothing else.\n\n" + PLAN_RULES


def read_json(text):
    """Get the JSON object out of a reply that may have extra text around it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the reply")
    return json.loads(text[start:end + 1], strict=False)  # allow line breaks inside text


def tidy(plan):
    """Repair harmless slips: models often put these two fields inside args."""
    for o in plan.get("objects") or [] if isinstance(plan, dict) else []:
        if isinstance(o, dict) and isinstance(o.get("args"), dict):
            for key in ("describe", "organic"):
                if key in o["args"]:
                    o.setdefault(key, o["args"].pop(key))
                    o["args"].pop(key, None)


def review(plan):
    """Return (errors, solids, changes). solids is None if it cannot be built."""
    tidy(plan)
    errors = check_format(plan)
    if errors:
        return errors, None, []
    try:
        changes = fix_contradictions(plan)
        solids = build_solids(plan)
        return check_layout(plan, solids), solids, changes
    except Exception as exc:  # the 3D library has error types of its own
        return [f"Building failed: {exc}"], None, []


def add_changes(plan, changes):
    """Add notes about contradictions, replacing older ones about the same object."""
    for c in changes:
        start = c.split(" measures ")[0]
        plan["notes"] = [n for n in plan["notes"] if not n.startswith(start)] + [c]


def make_plan(llm, prompt, attempts=4, log=print):
    """Ask for a plan and send mistakes back until it is right.
    Returns (plan, solids, remaining_errors), using the best plan it got."""
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    best = None
    reason = "turn the prompt into a plan"
    for attempt in range(1, attempts + 1):
        reply = llm.chat(config.FAST, messages, agent="planner", reason=reason, max_tokens=8000)
        try:
            plan = read_json(reply)
            errors, solids, changes = review(plan)
        except ValueError as exc:
            plan, solids, changes = None, None, []
            errors = [f"The reply was not valid JSON: {exc}"]
        if solids is not None and (best is None or len(errors) < len(best[2])):
            notes = plan.get("notes")
            plan["notes"] = [str(n) for n in notes] if isinstance(notes, list) else []
            add_changes(plan, changes)
            best = (plan, solids, errors)
        if not errors:
            log(f"Planner: plan accepted on attempt {attempt}")
            return best
        log(f"Planner: attempt {attempt} has {len(errors)} problem(s)")
        for e in errors:
            log(f"  - {e}")
        reason = f"fix {len(errors)} problem(s): {errors[0][:120]}"
        messages = messages[:2] + [
            {"role": "assistant", "content": reply or "(empty)"},
            {"role": "user", "content": "Code found these problems:\n- " + "\n- ".join(errors)
             + "\nChange only what is needed. Reply with the full corrected JSON."}]
    if best is None:
        raise RuntimeError("The planner never produced a plan that can be built.")
    return best
