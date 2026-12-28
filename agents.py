"""The agents the supervisor can send work to.

Each one takes the shared state (a dictionary saved as state.json), does one job
and returns one sentence saying what happened. Builder and checker are plain code.
"""
import base64
import copy
import json
import re
import threading
import zlib
from pathlib import Path

import numpy as np

import config
import edits
import faults
import sandbox
import shapes
from checks import MIN_WALL, check_closed, check_holes, check_one_piece, shells, thinnest_wall, to_trimesh
from llm import BudgetExceeded, LLMError
from planner import SYSTEM, add_changes, make_plan, read_json, review
from render import closeup, scene_sheet
from scene import build_objects, build_solids, check_scene, load_objects
from team import together

STATE = threading.Lock()  # vision and the auditor may work at the same time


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
    return f"Planned objects: {names}. " + (
        f"{len(errors)} layout problem(s) remain." if errors else "Layout is valid.")


MODEL_PROMPT = """Write code for one small 3D-printable object.

Object: {name}: {describe}
It belongs to this scene: "{prompt}"
{around}Make only this object. The others are made by someone else.
Size: {width} wide (x), {depth} deep (y), {height} high (z) mm. Your result is scaled to exactly
this size, so build it close to these proportions.

{guide}

Rules:
- Store the finished solid in a variable called result.
- It must be ONE connected solid. Use drop() or stack() to put parts on each other. Otherwise
  make parts overlap by at least 1 mm. Touching is not enough.
- Every wall, rod and plate must be at least 2 mm thick, also after scaling.
- Do not hollow things out unless the description needs an opening.
- Give it a flat bottom to stand on.
- Its front faces the viewer, towards -y, unless the description says that it is seen from its side.
  Code turns the finished object afterwards ("turn" in the plan), so never turn it yourself.
- Use 4 to 12 simple, chunky parts that make the object recognisable from its outline alone.

Example 1, a wishing well:
```python
wall = cylinder(24, 14) - move(cylinder(17, 14), 0, 0, 3)
posts = move(box(3, 3, 26), -9.5, 0, 0) + move(box(3, 3, 26), 9.5, 0, 0)
roof = plate([[-16, 0], [16, 0], [0, 11]], 22)
body = wall + posts
result = body + drop(roof, body)
```
Example 2, a toy truck driving towards -x:
```python
chassis = move(box(44, 16, 5), 0, 0, 4)
cab = drop(move(box(13, 16, 14), -15, 0, 0), chassis)
load = drop(move(box(27, 16, 10), 7, 0, 0), chassis)
truck = chassis + cab + load
for x in [-14, 13]:
    for y in [-7, 7]:
        wheel = turn(cylinder(10, 4), 90, 0, 0)
        truck = truck + move(wheel, x, y + 2, 5)
result = truck
```
Reply with only the code in one ```python block."""


def read_code(reply):
    """The code in a reply. With several blocks, the last one that sets a result."""
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)(?:```|\Z)", reply, re.S)
    blocks = [b for b in blocks if "result" in b] or blocks
    return (blocks[-1] if blocks else reply).strip()


def shape_problems(o, code, raw):
    """Problems of one written shape, in words that help to repair the code.
    Positions are in the coordinates of the code, before scaling."""
    name, size = o["name"], [o["args"][k] for k in ("width", "depth", "height")]
    mesh, raw_mesh = to_trimesh(shapes.build_shape({**o, "code": code})), to_trimesh(raw)
    low, extents = raw_mesh.bounds[0], raw_mesh.extents
    problems = []
    if not check_closed(mesh, name)["passed"]:
        problems.append("the surface is not closed; make parts overlap clearly instead of just touching")
    if not check_one_piece(mesh, name)["passed"]:
        pieces = sorted((p for p in shells(raw_mesh) if p.volume > 0), key=lambda p: -p.volume)
        text = [f"piece {i}: " + ", ".join(f"{a} {p.bounds[0][k]:.1f}..{p.bounds[1][k]:.1f}"
                                           for k, a in enumerate("xyz")) for i, p in enumerate(pieces[:5], 1)]
        problems.append(f"the result falls apart into {len(pieces)} separate pieces, but it must be one. "
                        f"The biggest is piece 1. Join the others to it, for example with drop(): " + "; ".join(text))
    if not shapes.is_organic(o):
        thin, spot = thinnest_wall(mesh, where=True)
        if thin < MIN_WALL:
            spot = low + (spot - mesh.bounds[0]) / mesh.extents * extents
            problems.append(f"a wall is only {thin:.2f} mm thick after scaling, but at least {MIN_WALL} is needed. It is "
                            f"near x {spot[0]:.1f}, y {spot[1]:.1f}, z {spot[2]:.1f}. Make that part thicker or remove it")
    if o.get("holes") is not None:
        holes = check_holes(mesh, name, o["holes"])
        if not holes["passed"]:
            problems.append(f"it has {holes['measured']} through-holes but needs {o['holes']}")
    stretch = [s / e for s, e in zip(size, extents)]
    if max(stretch) > 1.8 * min(stretch):
        problems.append(f"the code makes it {extents[0]:.0f} x {extents[1]:.0f} x {extents[2]:.0f} mm, so scaling to "
                        f"{size[0]} x {size[1]} x {size[2]} mm would distort it. Use the right proportions")
    return problems


def surroundings(plan, name):
    """What stands around one object, in words, so its modeller knows what it is used with."""
    boxes = {}
    for n, solid in build_solids(plan).items():
        b = solid.bounding_box()
        boxes[n] = [list(b[:3]), list(b[3:])]
    grounds = {o["name"] for o in plan["objects"] if o.get("rests_on") is None}
    words = [f"{relation(boxes[name], boxes[n])} {n}" for n in boxes
             if n != name and n not in grounds and relation(boxes[name], boxes[n])]
    o = next(o for o in plan["objects"] if o["name"] == name)
    text = f"In the scene it is {', '.join(words[:6])}. " if words else ""
    return text + (f"Code will turn it by {o['turn']} degrees. " if o.get("turn") else "")


def as_picture(path):
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def shape_mesh(o, code):
    return to_trimesh(shapes.build_shape({**o, "code": code}))


def write_shape(llm, o, prompt, folder, models, log=print, around="", tag=""):
    """Ask for code until the shape has no problems. Returns (code, problems, tries).
    With o["draft"] it repairs that version. Complaints of vision go with it word for word,
    and models that can see also get a close-up picture of the shape."""
    first = [{"role": "user", "content": MODEL_PROMPT.format(
        name=o["name"], describe=o["describe"], prompt=prompt, guide=sandbox.GUIDE, around=around, **o["args"])}]
    best, messages, reason = None, first, f"write the shape of {o['name']}"
    draft = o.get("draft") or {}
    complaints, picture = list(draft.get("complaints") or []), None
    jobs = Path(folder) / "jobs"
    done = len(list(jobs.glob(f"{o['name']}_*"))) if jobs.exists() else 0

    def ask_again(code, problems):
        return first + [{"role": "assistant", "content": f"```python\n{code}\n```"}, {"role": "user", "content":
                        "Problems with this code:\n- " + "\n- ".join(problems + [c for c in complaints if c not in problems])
                        + "\nKeep what works. Reply with the full corrected code."}]
    if draft:  # repair the last version instead of starting from nothing
        messages = ask_again(draft["code"], list(draft["problems"]) or complaints or ["it must match the description above"])
        reason = f"repair the shape of {o['name']}" + (f": {complaints[0]}" if complaints else "")
        if complaints:
            try:
                picture = Path(folder) / f"closeup_{o['name']}_{done + 1}.png"
                closeup({o["name"]: shape_mesh(o, draft["code"])}, picture)
            except Exception:  # the words alone still help
                picture = None
    for attempt, model in enumerate(models, 1):
        sent = messages
        if picture and model in config.SEES:
            sent = messages[:-1] + [{"role": "user", "content": [
                {"type": "text", "text": messages[-1]["content"] + "\nThe picture shows how it looked when this was said."},
                as_picture(picture)]}]
        try:
            code = read_code(llm.chat(model, sent, agent="modeller", reason=reason[:200], max_tokens=16000))
        except LLMError:
            if best is None:
                raise
            break  # the connection is gone, so use the best version so far
        try:
            if not code:
                raise sandbox.SandboxError("the reply was empty. Think less and reply with the code")
            raw = sandbox.run_code(code, jobs / f"{o['name']}_{tag}{done + attempt}")
            problems = shape_problems(o, code, raw)
            if best is None or len(problems) < len(best[1]):
                best = (code, problems)
        except Exception as exc:  # the sandbox and the 3D library have error types of their own
            problems = [f"the code stopped with an error: {exc}"]
        if not problems:
            return code, [], attempt
        log(f"    {o['name']}, attempt {attempt} ({model.split('/')[-1]}): {problems[0][:150]}")
        reason = f"repair {o['name']}: {problems[0]}"
        messages = ask_again(code or "(empty)", problems)
    if best is None:
        raise ValueError(f"no working code for {o['name']} after {len(models)} attempts: {problems[0]}")
    return best[0], best[1], len(models)


CHOOSE_PROMPT = """Two versions of one 3D model were made. Row 1 shows version A, row 2 shows version B.
Wanted: {name}: {describe}
It belongs to this scene: "{prompt}"
{complaints}
Choose the version that a stranger would recognise more easily: all its parts are there, in the right place,
the right way up, and in good proportion. Simple, stylised shapes are fine. Colour and texture do not exist here.
"mistakes" lists only what is clearly wrong in the version you chose, such as a part that is missing or upside down.
It is usually empty. Reply with one JSON object only:
{{"best": "A", "why": "short reason", "mistakes": []}}"""


def choose_version(llm, o, one, two, prompt, folder, complaints=()):
    """Vision compares two versions of a shape in close-up. Returns (index, why, mistakes)."""
    swap = zlib.crc32(o["name"].encode()) % 2  # so that no model is always version A
    versions = [two, one] if swap else [one, two]
    try:
        number = len(list(Path(folder).glob(f"choice_{o['name']}_*.png"))) + 1
        path = Path(folder) / f"choice_{o['name']}_{number}.png"
        closeup({"A": shape_mesh(o, versions[0]), "B": shape_mesh(o, versions[1])}, path, size=300)
        data = ask_json(llm, config.VISION, [{"role": "user", "content": [{"type": "text", "text": CHOOSE_PROMPT.format(
            name=o["name"], describe=o["describe"], prompt=prompt, complaints=(
                "One of them was made to solve this: " + "; ".join(complaints)) if complaints else "")}, as_picture(path)]}],
            "vision", f"choose the better of two versions of {o['name']}")
        best = str(data.get("best", "A")).strip().upper()[:1]
        mistakes = data.get("mistakes") if isinstance(data.get("mistakes"), list) else []
        return (best == "B") ^ bool(swap), str(data.get("why") or ""), [str(m) for m in mistakes if str(m).strip()][:3]
    except BudgetExceeded:
        raise
    except Exception:  # no choice is no reason to lose both versions
        return int(bool(complaints)), "vision could not choose", []


def new_shape(state, llm, o, folder, around):
    """Two different models write the shape side by side, and vision picks one.
    Without vision nobody could choose, so then the models only take turns."""
    if not (config.RIVALS and state["use_vision"]) or o.get("draft"):
        models = config.REPAIRERS if (o.get("draft") or {}).get("complaints") else config.MODELLERS
        return (*write_shape(llm, o, state["prompt"], folder, models, around=around), "", [])
    pair = config.MODELLERS[:2]
    tries = together([lambda m=m, t=t: write_shape(llm, o, state["prompt"], folder, [m, m], around=around, tag=t)
                      for m, t in zip(pair, "ab")])
    for _, error in tries:
        if isinstance(error, (BudgetExceeded, KeyboardInterrupt)):
            raise error
    done = [(r, m) for (r, error), m in zip(tries, pair) if r]
    if not done:
        raise tries[0][1]
    count = sum(r[2] for r, _ in done)
    good = [(r, m) for r, m in done if not r[1]]
    if len(good) == 2:
        pick, why, mistakes = choose_version(llm, o, good[0][0][0], good[1][0][0], state["prompt"], folder)
        (code, _, _), model = good[pick]
        return code, [], count, f"vision chose the version of {model.split('/')[-1]}: {why[:160]}", mistakes
    if good:
        return good[0][0][0], [], count, "", []
    (code, problems, _), _ = min(done, key=lambda d: len(d[0][1]))  # neither is right, so repair the better one
    repaired = write_shape(llm, {**o, "draft": {"code": code, "problems": problems}}, state["prompt"], folder, pair, around=around)
    if len(repaired[1]) <= len(problems):
        code, problems = repaired[:2]
    return code, problems, count + repaired[2], "", []


def complaints(state):
    """{custom object: [what vision says is wrong with its shape]}, as far as the modeller may still try."""
    if not state["plan"]:
        return {}
    old = {o["name"] for o in state["original"]["objects"]} if state["edit"] else set()
    out = {}
    for o in state["plan"]["objects"]:
        if o["shape"] != "custom" or not o.get("code") or o["name"] in old:
            continue
        if state["retries"].get(o["name"], 0) >= config.MAX_RETRIES:
            continue
        said = [i for i in state["issues"] if i["from"] == "vision"
                and str(i.get("object")).strip().lower().replace(" ", "_") == o["name"].lower()]
        if said:
            out[o["name"]] = said
    return out


def in_words(issues):
    return [f"someone looked at a picture of it and said: {i['problem']}" + (f". Suggestion: {i['fix']}" if i.get("fix") else "")
            for i in issues]


def twins(plan, o):
    """Other custom objects that are described in the same words with the same sizes: four equal chairs."""
    def kind(x):
        return (" ".join(str(x.get("describe")).lower().split()), sorted(x["args"].items()), bool(x.get("organic")), x.get("holes"))
    return [x for x in plan["objects"] if x is not o and x["shape"] == "custom" and o["shape"] == "custom" and kind(x) == kind(o)]


def modeller(state, llm, folder, instruction):
    """Writes code for custom objects, or repairs shapes with defects or complaints. All of them at the same time."""
    weak, said = state["weak"], complaints(state)
    todo = [o for o in state["plan"]["objects"] if o["shape"] == "custom"
            and (not o.get("code") or o["name"] in weak and state["retries"].get(o["name"], 0) < config.MAX_RETRIES or o["name"] in said)]

    seen = []  # equal things are written once and shared
    for o in todo:
        if not any(o is t or o.get("code") == t.get("code") and not o.get("draft") and o in twins(state["plan"], t) for t in seen):
            seen.append(o)
    todo = seen

    def work(o):
        name, around = o["name"], surroundings(state["plan"], o["name"])
        if not o.get("code"):
            return new_shape(state, llm, o, folder, around)
        words = in_words(said.get(name, []))
        draft = {"code": o["code"], "problems": weak.get(name, []), "complaints": words}
        code, problems, tries = write_shape(llm, {**o, "draft": draft}, state["prompt"], folder,
                                            config.REPAIRERS if words else config.MODELLERS, around=around)
        if len(problems) > len(weak.get(name, [])):
            return o["code"], weak.get(name, []), tries, "the earlier version was better and was kept", []
        if words:  # the new version must really look better than the old one
            new, why, mistakes = choose_version(llm, o, o["code"], code, state["prompt"], folder, words)
            if not new:
                return o["code"], weak.get(name, []), tries, f"vision still prefers the earlier version: {why[:160]}", []
            return code, problems, tries, f"vision prefers the new version: {why[:160]}", mistakes
        return code, problems, tries, "", []
    answers = together([lambda o=o: work(o) for o in todo], config.AT_ONCE)
    done, errors, changed = [], [], False
    for o, (answer, error) in zip(todo, answers):
        name = o["name"]
        if o.get("code"):
            state["retries"][name] = state["retries"].get(name, 0) + 1
        if error is not None:
            errors.append((name, error))
            continue
        code, problems, tries, remark, mistakes = answer
        changed |= o.get("code") != code
        for t in twins(state["plan"], o):
            if t.get("code") == o.get("code") and not t.get("draft"):
                t["code"] = code
                weak.pop(t["name"], None)
                if problems:
                    weak[t["name"]] = problems
        if name in said:
            gone = [i["problem"] for i in said[name]]
            state["issues"] = [i for i in state["issues"] if i["problem"] not in gone]
            if o["code"] == code:
                state["dismissed"] += gone  # tried, compared in close-up, and not better
            elif state["looks"] >= config.MAX_LOOKS:
                state["not_rechecked"] = state["not_rechecked"] + said[name]
        o["code"] = code
        o.pop("draft", None)
        weak.pop(name, None)
        if problems:
            weak[name] = problems
        if mistakes and state["retries"].get(name, 0) < config.MAX_RETRIES:
            state["issues"] += [{"from": "vision", "object": name, "problem": f"{name}: {m}", "fix": ""} for m in mistakes
                                if f"{name}: {m}" not in state["dismissed"]]
        done.append(f"{name} ({tries} attempt(s)" + (f", {remark}" if remark else "")
                    + (f", still has problems: {'; '.join(problems)[:300]}" if problems else "")
                    + (f", but vision sees a mistake: {'; '.join(mistakes)[:200]}" if mistakes else "") + ")")
    if changed:
        state["checked"] = state["seen"] = False
    for _, error in errors:
        if isinstance(error, (BudgetExceeded, KeyboardInterrupt)) or not done:
            raise error
    return ("Wrote " + ", ".join(done) if done else "No shape needed work") + "".join(f". {n} failed: {str(e)[:150]}" for n, e in errors)


def builder(state, llm, folder, instruction):
    state["damaged"] = []
    names = build_objects(state["plan"], folder, state["built"])
    if names:
        state["checked"] = state["seen"] = False
    kept = len(state["plan"]["objects"]) - len(names)
    lost = faults.after_build(state, folder)
    names = [n for n in names if n != lost]
    return f"Built {', '.join(names) or 'nothing'}; {kept} object(s) left untouched."


def checker(state, llm, folder, instruction):
    results, damaged = check_scene(state["plan"], folder)
    state["checks_run"] += 1
    state["results"], state["checked"] = results, True
    state["damaged"] = damaged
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
Where things stand, measured by code: {places}{turned}
{settled}
Code has already checked sizes, gaps, overlaps and wall thickness, so do not judge those.
In views from an angle, things can hide each other. The measured positions are always right: never
report a left, right, behind or in front that contradicts them. "Beside" allows a gap.
Shapes are simple and stylised on purpose. Report only clear mistakes a person would notice:
- something the person asked for is missing, or the count is wrong
- an object cannot be recognised as what it should be
- an object is in the wrong place (left, right, beside, in front, on top) or faces the wrong way
- sizes look absurd next to each other

First count what you see. Then reply with one JSON object only:
{{"seen": {{"thing": count}}, "issues": [{{"object": "name", "problem": "what is wrong", "fix": "what to change"}}]}}
Use an empty issues list if the scene is right."""


def relation(a, b):
    """How box a stands to box b, in words, or "" if they share the same spot.
    A box is [[x0, y0, z0], [x1, y1, z1]]. The viewer looks along +y."""
    words = []
    if a[1][1] <= b[0][1]:
        words.append("in front of")
    elif a[0][1] >= b[1][1]:
        words.append("behind")
    if a[1][0] <= b[0][0]:
        words.append("to the left of")
    elif a[0][0] >= b[1][0]:
        words.append("to the right of")
    if not words and abs(a[0][2] - b[1][2]) < 0.5:
        words.append("on top of")
    return " and ".join(words)


def edit_facts(state):
    """Compare every object before and after an edit, measured by code.
    A model cannot see the earlier scene, so without this it would guess."""
    old, new = state["original"], state["plan"]

    def boxes(plan):
        found = {}
        for n, solid in build_solids(plan).items():
            b = solid.bounding_box()
            found[n] = [list(b[:3]), list(b[3:])]
        return found

    def numbers(b):
        return [b[1][k] - b[0][k] for k in range(3)] + [(b[0][k] + b[1][k]) / 2 for k in range(2)] + [b[0][2]]
    before, now = boxes(old), boxes(new)
    stands = [{o["name"]: o.get("rests_on") for o in p["objects"]} for p in (old, new)]
    grounds = {n for s in stands for n, on in s.items() if on is None}
    labels = ("width", "depth", "height", "centre x", "centre y", "height of its foot above the ground")
    lines, same = [], []
    for n in list(before) + [n for n in now if n not in before]:
        if n not in before:
            lines.append(f"- {n}: added, stands on {stands[1][n] or 'the ground'}")
            continue
        if n not in now:
            lines.append(f"- {n}: removed")
            continue
        v0, v1 = numbers(before[n]), numbers(now[n])
        text = [f"{label} {x:.1f} -> {y:.1f} mm (change {y - x:+.1f})"
                for label, x, y in zip(labels, v0, v1) if abs(x - y) >= 0.05]
        if stands[0][n] != stands[1][n]:
            text.append(f"stood on {stands[0][n] or 'the ground'}, NOW STANDS ON TOP OF {stands[1][n] or 'the ground'}")
        if any(abs(x - y) >= 0.05 for x, y in zip(v0[3:], v1[3:])):
            for other in before:
                if other == n or other not in now or other in grounds:
                    continue
                # A lamp in front of the left end of a sofa is on its left side, so say that as well.
                was, is_ = (full_relation(x[n], x[other]) for x in (before, now))
                text.append(f"was {was} {other}, now {is_} {other}")
        if text:
            lines.append(f"- {n}: " + "; ".join(text))
        else:
            same.append(n)
    return "\n".join(lines or ["- nothing has changed yet"]) + f"\n- unchanged: {', '.join(same) or 'nothing'}"


def full_relation(a, b):
    """Like relation, but always says something about left and right too."""
    words = relation(a, b)
    if "left" in words or "right" in words or "on top" in words:
        return words
    return f"{words} and {centre_side(a, b)}" if words else centre_side(a, b)


def centre_side(a, b):
    dx = (a[0][0] + a[1][0] - b[0][0] - b[1][0]) / 2
    return "level with" if abs(dx) < 1 else "towards the left end of" if dx < 0 else "towards the right end of"


def about_the_edit(issue):
    """True for a remark on whether an edit was done. Vision has never seen the old scene."""
    return bool(re.search(r"taller|shorter|wider|bigger|smaller|height|other side|opposite|unchanged|moved|original"
                          r"|as requested|as per|before|\bmm\b", f"{issue['problem']} {issue.get('fix')}".lower()))


def places(meshes):
    """Where things stand, in words. Bare coordinates do not work: in a real run the vision
    model took a smaller y for "behind" and asked to move correct mushrooms again and again."""
    names = [n for n in meshes]
    whole = max(names, key=lambda n: np.prod(meshes[n].extents[:2]))  # the base touches everything
    out = []
    for a in names:
        text = []
        for b in names:
            if a == b or whole in (a, b):
                continue
            words = relation(meshes[a].bounds, meshes[b].bounds)
            if words:
                text.append(f"{words} {b}")
        if text:
            out.append(f"{a} is " + ", ".join(text))
    return "; ".join(out) or "nothing stands side by side here"


def turned(plan):
    """Which way things were turned. In a picture the back of a chair is easy to take for its front."""
    ways = {90: "to the right", 180: "away from the viewer", 270: "to the left"}
    words = [f"{o['name']} faces {ways[o['turn']]}" for o in plan["objects"] if o.get("turn") in ways and not shapes.is_organic(o)]
    return ". Turned by the plan: " + ", ".join(words) if words else ""


def outside_the_edit(issue, state):
    """True for a remark on something that the requested change does not mention, so it must stay as it is."""
    if not state["edit"]:
        return False
    allowed = edits.scope(state["edit"], state["original"]["objects"])
    name = str(issue.get("object")).strip().lower().replace(" ", "_")
    return allowed is not None and name not in {n.lower() for n in allowed} and any(
        name == o["name"].lower() for o in state["original"]["objects"])


def about_settled_size(issue, settled):
    """True for a remark on the size of something whose size could not be as asked."""
    text = f"{issue.get('object')} {issue['problem']}".lower()
    names = {n for c in settled for n in re.findall(r"'(\w+)'", c.lower())}
    return (any(n in text for n in names)
            and bool(re.search(r"\bmm\b|\bsize|small|large|reduced|shrunk|contradict", text)))


def vision(state, llm, folder, instruction):
    state["looks"] += 1
    meshes = load_objects(state["plan"], folder)
    path = Path(folder) / f"vision_{state['looks']}.png"
    legend = scene_sheet(meshes, path, cutaway=any(o.get("inside") for o in state["plan"]["objects"]))
    settled = [n for n in state["plan"]["notes"] if n.startswith("CONTRADICTION")]
    impossible = [n for n in state["plan"]["notes"] if n.startswith("NOT POSSIBLE")]
    text = VISION_PROMPT.format(prompt=state["prompt"], places=places(meshes), turned=turned(state["plan"]), settled=(
        "The scene was changed afterwards. You cannot see how it was before, and code compares the two versions, "
        "so do not judge whether that change was made.\n" if state["edit"] else "") + ((
        "The request cannot be built exactly as written. This is already solved and reported, so it is NOT a mistake:\n"
        + "\n".join(settled + impossible) + "\n") if settled or impossible else ""),
                                legend=", ".join(f"{n} is {c}" for n, c in legend.items()))
    image = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()
    data = ask_json(llm, config.VISION, [{"role": "user", "content": [
        {"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": image}}]}],
        "vision", instruction or "look at the scene")
    found = [i for i in data.get("issues") or [] if isinstance(i, dict) and i.get("problem")]
    ignored = [i for i in found if about_settled_size(i, settled) or (state["edit"] and about_the_edit(i))
               or outside_the_edit(i, state)]
    found = [i for i in found if i not in ignored]
    with STATE:
        state["issues"] = [i for i in state["issues"] if i["from"] != "vision"] + [
            {"from": "vision", "object": str(i.get("object")), "problem": str(i["problem"]),
             "fix": str(i.get("fix", ""))} for i in found if str(i["problem"]) not in state["dismissed"]]
        state["seen"] = True
    new = [i["problem"] for i in state["issues"] if i["from"] == "vision"]
    return f"Looked at {path.name}. Saw {data.get('seen')}. " + (
        f"{len(new)} issue(s): {'; '.join(new)}" if new else "No issues.") + (
        f" Ignored {len(ignored)} remark(s) about things that code has already settled." if ignored else "")


AUDIT_PROMPT = """Compare a request with a list of objects. The list may be wrong or incomplete.
Request: "{prompt}"
Objects: {objects}

Write down every separate thing the request asks for and how many. Read this from the request,
not from the list. Parts of a thing (steps, handrail, legs, shelves, towers, arch, battlements, a hole)
are not separate things: they belong to the object they are part of. "includes" says what an object
already has.
For each thing, give the names from the list that match it.
Reply with one JSON object only:
{{"needed": [{{"thing": "mug", "count": 2, "matched": ["mug_1", "mug_2"]}}]}}"""


EDIT_AUDIT_PROMPT = """A finished 3D scene was changed. Judge whether the change is exactly what was asked.
Requested change: "{edit}"

Measured by code, before -> now:
{facts}

Split the request into its parts and judge each one with these numbers only.
- "10 mm taller" means: the change in height is +10 mm. More or less than that is wrong.
- "to the other side of the sofa" means: it was left of the sofa and is now right of it, or the reverse.
  "Towards the left end" counts as left, and "towards the right end" as right.
- "on the table" means: it NOW STANDS ON TOP OF the table. That line is always true, so then this part is done.
- Objects the request does not mention must be unchanged.
Reply with one JSON object only:
{{"parts": [{{"part": "bookshelf 10 mm taller", "object": "bookshelf", "measured": "what the numbers say",
  "done": true, "fix": "empty, or the exact final value needed"}}]}}"""


def audit_edit(state, llm):
    data = ask_json(llm, config.FAST, [{"role": "user", "content": EDIT_AUDIT_PROMPT.format(
        edit=state["edit"], facts=edit_facts(state))}], "auditor", "compare the scene before and after the edit")
    return [{"from": "auditor", "object": str(p.get("object")), "fix": str(p.get("fix") or ""),
             "problem": f"the edit is not right yet: {p.get('part')} ({p.get('measured')})"}
            for p in data.get("parts") or [] if isinstance(p, dict) and p.get("done") is False]


def auditor(state, llm, folder, instruction):
    """Reads the original prompt again, so it can notice things the plan has lost."""
    objects = [{"name": o["name"], "shape": o["shape"], "includes": o.get("describe") or
                " ".join((shapes.LIBRARY[o["shape"]].__doc__ or o["shape"]).split())} for o in state["plan"]["objects"]]
    data = ask_json(llm, config.FAST, [{"role": "user", "content": AUDIT_PROMPT.format(
        prompt=state["prompt"], objects=json.dumps(objects))}],
        "auditor", instruction or "compare the plan with the original prompt")
    names, found = {o["name"] for o in objects}, []
    needs = [n for n in data.get("needed") or [] if isinstance(n, dict)]
    taken = {str(m) for n in needs for m in (n.get("matched") if isinstance(n.get("matched"), list) else [])}
    for need in needs:
        try:
            count, matched = int(need["count"]), set(map(str, need.get("matched") or [])) & names
        except (KeyError, TypeError, ValueError):
            continue
        # The model sometimes forgets to match an object that is plainly there.
        word = (re.findall(r"[a-z]+", str(need.get("thing")).lower()) or ["?"])[-1]
        word = word[:-1] if word.endswith("s") and len(word) > 3 else word
        matched |= {n for n in names - taken if word in re.findall(r"[a-z]+", n.lower())}
        if len(matched) < count:
            found.append({"from": "auditor", "object": str(need.get("thing")),
                          "problem": f"the prompt asks for {count} x {need.get('thing')} but the plan has {len(matched)}",
                          "fix": f"add {count - len(matched)} more"})
    if state["edit"]:
        found += audit_edit(state, llm)
    with STATE:
        state["issues"] = [i for i in state["issues"] if i["from"] != "auditor"] + [
            i for i in found if i["problem"] not in state["dismissed"]]
        state["audited"] = True
    return "; ".join(i["problem"] for i in found) or "Everything in the prompt is in the plan."


FIX_PROMPT = """You are now repairing an existing plan. Request: "{prompt}"

Current plan: {plan}

Problems to solve:
{problems}
{settled}{instruction}
Change as little as possible. Objects you do not mention stay exactly as they are.
If something faces the wrong way, change its "turn".
If an object moves, also move whatever rests on it. If a size the request states has changed,
update "size" too. If a custom object looks wrong, give it a better "describe" and it will be
modelled again. You may dismiss a problem reported by "vision" if it is clearly mistaken,
but never one from code, auditor or user.
Reply with one JSON object only:
{{"change": [{{"name": "sofa", "set": {{"x": 10, "args": {{"width": 60}}}}}}],
 "add": [full object entries], "remove": ["name"],
 "dismiss": [{{"problem": number, "why": "reason"}}], "note": "one sentence on what you changed"}}
Inside "args", give only the values that change."""


EDIT_RULE = """
This is an edit of a finished scene. Requested change: "{edit}"
The scene BEFORE the edit: {before}
Measured so far, before -> now:
{facts}
Words such as "10 mm taller" or "the other side" are relative to the scene BEFORE the edit, never to
the current plan. Work out the final value from BEFORE and set exactly that. Never apply a change twice.
"""


# Every setup gets this rule, and code checks it for every setup (edits.py).
KEEP_THE_REST = """Everything the request does not mention must stay exactly the same. An object that only moves keeps its
size and its shape. An object that only gets wider keeps its depth and height. Code refuses anything else."""


def open_problems(state):
    """Everything still wrong that a change of plan could solve."""
    out = [{"from": "code", "problem": f"{r['check']} failed on {r['target']}: measured {r['measured']}, "
                                       f"needed {r['limit']}"}
           for r in state["results"] if not r["passed"]] if state["checked"] else []
    return out + state["issues"]


PLAN_KEYS = {"shape", "args", "size", "holes", "rests_on", "inside", "x", "y", "turn", "describe", "organic"}


def apply_fix(plan, fix, weak=None, said=None):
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
        # Anything else, such as a made-up "z", would look like a change without being one.
        new = {k: v for k, v in new.items() if k in PLAN_KEYS}
        if "describe" in new or new.get("shape", o["shape"]) != o["shape"]:
            code = o.pop("code", None)  # the shape must be written again
            if code and new.get("shape", "custom") == "custom":
                o["draft"] = {"code": code, "problems": list((weak or {}).get(o["name"], [])),
                              "complaints": in_words((said or {}).get(o["name"], []))}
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
        settled="Already solved and reported by code, so leave it as it is:\n" + "\n".join(notes) + "\n" if (
            notes := [n for n in state["plan"]["notes"] if n.startswith("CONTRADICTION")]) else "",
        instruction=(f"Your last repair was refused, so try something different: {state['last_rejection']}\n"
                     if state["last_rejection"] else "") + (f"Supervisor says: {instruction}\n" if instruction else "") + (EDIT_RULE.format(
            edit=state["edit"], before=brief(state["original"]), facts=edit_facts(state)) + KEEP_THE_REST + "\n"
            if state["edit"] else ""))}]
    original, strict = (state["original"] if state["edit"] else None), state["edit_refusals"] < 1
    said = {}
    for i in state["issues"]:
        if i["from"] == "vision":
            said.setdefault(str(i.get("object")).strip().lower().replace(" ", "_"), []).append(i)
    reason, errors = instruction or "repair the plan", []
    for _ in range(attempts):
        reply = llm.chat(config.FAST, messages, agent="fixer", reason=reason[:200], max_tokens=6000)
        fix, changes = {}, []
        try:
            fix = read_json(reply)
            plan = apply_fix(state["plan"], fix, state["weak"], {o["name"]: said.get(o["name"].lower(), []) for o in state["plan"]["objects"]})
            errors, _, changes = review(plan, state["prompt"], original, strict)
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            errors = [f"The reply could not be used: {exc}"]
        if not errors:
            break
        messages = messages[:2] + [{"role": "assistant", "content": reply or "(empty)"},
                                   {"role": "user", "content": "That change causes problems:\n- " + "\n- ".join(errors)
                                    + "\nReply with a corrected JSON object that replaces your last one."}]
        reason = f"the repair caused a problem: {errors[0][:120]}"
    if errors:
        # Perhaps the edit really needs it, for example to make room. Next time it is allowed, and reported.
        state["edit_refusals"] += all(e.startswith("NOT ASKED FOR") for e in errors)
        state["rejected"], state["last_rejection"] = state["rejected"] + 1, "; ".join(errors)[:600]
        return "The repair was rejected and nothing changed: " + "; ".join(errors)
    state["rejected"], state["last_rejection"] = 0, ""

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
        if any(i["from"] == "auditor" for i in state["issues"]) and state["second_opinions"] < 2:
            state["second_opinions"] += 1  # they disagree, so the auditor must look again
            state["issues"] = [i for i in state["issues"] if i["from"] != "auditor"]
            state["audited"] = False
            return "Found nothing to change for the auditor's problem. The auditor should compare the plan again."
        return f"Changed nothing. Dismissed {len(dropped)} vision issue(s): {'; '.join(dropped)}"
    note = str(fix.get("note") or f"Changed {', '.join(touched)}")
    if any(i["from"] == "user" for i in state["issues"]):
        plan["notes"].append(f"EDIT: {note}")
    if original and not strict:
        extra = [e.replace("NOT ASKED FOR", "NOT ASKED FOR, BUT CHANGED") for e in edits.not_asked_for(state["edit"], original, plan)]
        plan["notes"] = [n for n in plan["notes"] if not n.startswith("NOT ASKED FOR")] + extra
    add_changes(plan, changes)
    # Vision problems repaired after its last look can no longer be confirmed. Say so in the report.
    state["not_rechecked"] = ([i for i in state["issues"] if i["from"] == "vision" and i["problem"] not in dropped]
                              if state["looks"] >= config.MAX_LOOKS else [])
    state["plan"], state["issues"] = plan, []
    waiting = {o["name"] for o in plan["objects"] if o["shape"] != "custom" or not o.get("code")}
    state["weak"] = {n: p for n, p in state["weak"].items() if n in after and n not in waiting}
    state["checked"] = state["seen"] = state["audited"] = False
    return f"{note} (changed: {', '.join(touched)}; dismissed {len(dropped)})"


AGENTS = {
    "modeller": (modeller, "writes the shape of custom objects as code, all at the same time. Also repairs a custom shape that "
                           "has defects, or that vision says looks wrong"),
    "planner": (planner, "writes a complete new plan from the prompt. Starts over, so use it only when there is no plan"),
    "builder": (builder, "makes the files of objects that are waiting or damaged, and leaves the others alone. Free"),
    "checker": (checker, "measures the built files with code and joins them into scene.stl. Free"),
    "vision": (vision, "looks at rendered pictures and reports what looks wrong"),
    "auditor": (auditor, "compares the plan with the original prompt to find missing things"),
    "fixer": (fixer, "changes the plan entries that cause open problems: size, place, direction, or how many there are"),
}
