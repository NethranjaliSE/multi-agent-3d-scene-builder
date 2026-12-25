"""Turn a plan into solids, find its problems, and save the finished scene.

No model is used here. A plan is a dictionary:
{"objects": [{"name": "mug", "shape": "mug", "args": {"diameter": 14, "height": 16},
              "size": [null, 14, 16],   # only sizes the prompt states, else null
              "holes": null,            # only if the prompt asks for a hole
              "rests_on": "table",      # null for the one object on the ground
              "inside": false,          # true = inside a closed_box
              "x": -25, "y": 0, "turn": 0}],
 "notes": ["anything that was changed, and why"]}
"""
import hashlib
import inspect
import io
import itertools
import json
from pathlib import Path

import numpy as np
import trimesh

import shapes
from checks import check_closed, result, run_all, to_manifold, to_trimesh

SINK = 0.1        # how far an object sinks into what it rests on, so they fuse
MIN_SPACING = 1   # clear space between objects that stand side by side
WALL = 1.6        # default wall of closed_box


# ---------- reading the plan ----------

def check_format(plan):
    """Return a list of mistakes in the plan's structure."""
    objects = plan.get("objects") if isinstance(plan, dict) else None
    if not isinstance(objects, list) or not objects:
        return ["The plan needs a non-empty 'objects' list."]
    if not all(isinstance(o, dict) for o in objects):
        return ["Every entry in 'objects' must be a JSON object."]
    errors = []
    names = [o.get("name") for o in objects]
    if (not all(isinstance(n, str) and n.replace("_", "").isalnum() for n in names)
            or len({str(n).lower() for n in names}) != len(names) or "scene" in names):
        errors.append("Every object needs a unique name of letters, digits and _ (not 'scene').")
    for o in objects:
        name, args = o.get("name"), o.get("args")
        build = shapes.LIBRARY.get(o.get("shape"))
        if build is None:
            errors.append(f"{name}: unknown shape '{o.get('shape')}'. Use one of {sorted(shapes.LIBRARY)}.")
        elif not isinstance(args, dict):
            errors.append(f"{name}: 'args' must be a JSON object.")
        else:
            try:
                inspect.signature(build).bind(**args)
            except TypeError as exc:
                errors.append(f"{name}: wrong args for {o['shape']}: {exc}.")
            if o["shape"] == "custom" and not (isinstance(o.get("describe"), str) and o["describe"].strip()):
                errors.append(f"{name}: a custom shape needs 'describe', a sentence saying what it looks like.")
            for key, value in args.items():
                if key == "handrail":
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000:
                    errors.append(f"{name}: '{key}' must be a number from 0 to 1000.")
                elif key in ("steps", "shelves") and (value != int(value) or not 1 <= value <= 60):
                    errors.append(f"{name}: '{key}' must be a whole number from 1 to 60.")
        if not all(isinstance(o.get(k, 0), (int, float)) for k in ("x", "y")):
            errors.append(f"{name}: x and y must be numbers.")
        if o.get("turn", 0) not in (0, 90, 180, 270):
            errors.append(f"{name}: turn must be 0, 90, 180 or 270.")
        size = o.get("size")
        if size is not None and not (isinstance(size, list) and len(size) == 3 and all(
                v is None or (isinstance(v, (int, float)) and v > 0) for v in size)):
            errors.append(f"{name}: size must be null or [x, y, z] with numbers or null.")
        if o.get("holes") is not None and not isinstance(o["holes"], int):
            errors.append(f"{name}: holes must be a whole number or null.")
        if o.get("rests_on") is not None and o["rests_on"] not in names:
            errors.append(f"{name}: rests_on '{o['rests_on']}' is not an object in the plan.")
    if sum(o.get("rests_on") is None for o in objects) != 1:
        errors.append("Exactly one object must have rests_on = null. Usually this is the base.")
    if not errors:
        parent = {o["name"]: o.get("rests_on") for o in objects}
        for name in names:
            seen, n = set(), name
            while n is not None and n not in seen:
                seen.add(n)
                n = parent[n]
            if n is not None:
                errors.append(f"{name}: rests_on goes round in a circle.")
    return errors


def fix_contradictions(plan):
    """Something inside a box must fit in it. If it does not, shrink it to the
    closest size that fits, and say so. Returns the list of changes."""
    changes = []
    by_name = {o["name"]: o for o in plan["objects"]}
    for o in plan["objects"]:
        box = by_name.get(o.get("rests_on"))
        if not o.get("inside") or box is None or box["shape"] != "closed_box":
            continue
        a = box["args"]
        room = [a[k] - 2 * a.get("wall", WALL) - 0.8 for k in ("width", "depth", "height")]
        extents = to_trimesh(shapes.build_shape(o)).extents
        factor = min(r / e for r, e in zip(room, extents))
        if factor >= 1 or factor <= 0:
            continue
        old = [round(float(e), 1) for e in extents]
        o["args"] = {k: round(v * factor, 2) if isinstance(v, (int, float)) else v
                     for k, v in o["args"].items()}
        new = [round(float(e), 2) for e in to_trimesh(shapes.build_shape(o)).extents]
        if o.get("size"):
            o["size"] = [None if s is None else n for s, n in zip(o["size"], new)]
        changes.append(
            f"CONTRADICTION: '{o['name']}' measures {old} mm but must fit inside '{box['name']}', which "
            f"has only {[round(r + 0.8, 1) for r in room]} mm of space. '{o['name']}' was reduced to {new} mm. "
            f"It also touches the floor of '{box['name']}', because the scene must be one piece.")
    return changes


# ---------- building ----------

def build_solids(plan):
    """Build every object and stand it on whatever it rests on."""
    by_name = {o["name"]: o for o in plan["objects"]}
    local, placed = {}, {}
    for name, o in by_name.items():
        local[name] = shapes.build_shape(o)
        if local[name].is_empty() or local[name].volume() <= 0:
            raise ValueError(f"{name}: these args give an empty shape.")

    def place(name):
        if name not in placed:
            o = by_name[name]
            z = 0.0
            if o.get("rests_on") is not None:
                parent = by_name[o["rests_on"]]
                bounds = place(o["rests_on"]).bounding_box()
                if o.get("inside") and parent["shape"] == "closed_box":
                    z = bounds[2] + parent["args"].get("wall", WALL) - SINK
                else:
                    z = bounds[5] - SINK
            placed[name] = local[name].rotate([0, 0, o.get("turn", 0)]).translate(
                [o.get("x", 0), o.get("y", 0), z])
        return placed[name]
    for name in by_name:
        place(name)
    return placed


def _span(solid):
    b = solid.bounding_box()
    return f"x {b[0]:.1f}..{b[3]:.1f}, y {b[1]:.1f}..{b[4]:.1f}"


def _expected_size(o):
    size = o.get("size")
    if size and o.get("turn", 0) in (90, 270):
        return [size[1], size[0], size[2]]
    return size


def check_layout(plan, solids):
    """Return placement mistakes in words the planner can act on."""
    errors = []
    by_name = {o["name"]: o for o in plan["objects"]}
    for name, o in by_name.items():
        b = solids[name].bounding_box()
        real = [b[3] - b[0], b[4] - b[1], b[5] - b[2]]
        tol = 0.05 if shapes.is_organic(o) else None
        for axis, want, got in zip("xyz", _expected_size(o) or [None] * 3, real):
            if want is not None and abs(want - got) > (want * tol if tol else 0.5):
                errors.append(f"{name}: size says {axis} = {want} but the shape measures {got:.1f}. "
                              f"Correct args, or set that size to null if the prompt does not state it.")
        if o.get("rests_on") is not None:
            p = solids[o["rests_on"]].bounding_box()
            if b[0] < p[0] - 0.01 or b[1] < p[1] - 0.01 or b[3] > p[3] + 0.01 or b[4] > p[4] + 0.01:
                errors.append(f"{name} covers {_span(solids[name])}, which goes past the edge of "
                              f"{o['rests_on']} ({_span(solids[o['rests_on']])}). Move or shrink it.")
    for a, b in itertools.combinations(by_name, 2):
        if by_name[a].get("rests_on") == b or by_name[b].get("rests_on") == a:
            continue
        gap = solids[a].min_gap(solids[b], MIN_SPACING + 1)
        if gap < MIN_SPACING:
            errors.append(f"{a} ({_span(solids[a])}) and {b} ({_span(solids[b])}) touch or overlap. "
                          f"Move one so they are at least {MIN_SPACING} mm apart.")
    whole = _union(solids).bounding_box()
    extents = [whole[i + 3] - whole[i] for i in range(3)]
    if max(extents) > 200:
        errors.append(f"The scene measures {[round(e, 1) for e in extents]} mm. "
                      f"The limit is 200 mm each way. Make it smaller and explain this in notes.")
    return errors


def _union(solids):
    out = None
    for solid in solids.values():
        out = solid if out is None else out + solid
    return out


def unwritten(plan):
    """Custom objects that still need their shape written."""
    return [o["name"] for o in plan["objects"] if o["shape"] == "custom" and not o.get("code")]


def spec_key(plan, solids, name):
    """Changes only when this object's own shape or position changes."""
    o = next(o for o in plan["objects"] if o["name"] == name)
    z = round(solids[name].bounding_box()[2], 4)
    spec = [o["shape"], sorted(o["args"].items()), o.get("x", 0), o.get("y", 0), o.get("turn", 0), z, o.get("code")]
    return hashlib.sha1(json.dumps(spec).encode()).hexdigest()


def pending(plan, built):
    """Names whose saved file is missing or out of date."""
    solids = build_solids(plan)
    return [n for n in solids if built.get(n) != spec_key(plan, solids, n)]


def build_objects(plan, folder, built):
    """Write STL files only for objects that need it. Updates `built`.
    Returns the names that were written."""
    parts = Path(folder) / "objects"
    parts.mkdir(parents=True, exist_ok=True)
    solids = build_solids(plan)
    names = [n for n in solids if built.get(n) != spec_key(plan, solids, n)
             or not (parts / f"{n}.stl").exists()]
    for name in names:
        to_trimesh(solids[name]).export(parts / f"{name}.stl")
        built[name] = spec_key(plan, solids, name)
    for old in parts.glob("*.stl"):
        if old.stem not in solids:
            old.unlink()
            built.pop(old.stem, None)
    return names


def load_objects(plan, folder):
    return {o["name"]: trimesh.load(Path(folder) / "objects" / f"{o['name']}.stl", force="mesh")
            for o in plan["objects"]}


def check_scene(plan, folder):
    """Measure the files on disk, not what we meant to build.
    Joins the objects into scene.stl. Returns (results, damaged): damaged lists
    objects whose file no longer matches the plan and must be built again."""
    folder = Path(folder)
    fresh = build_solids(plan)
    meshes, broken = {}, []
    for name, mesh in load_objects(plan, folder).items():
        closed = mesh.is_watertight and mesh.is_winding_consistent and mesh.volume > 0
        if not closed or to_manifold(mesh).is_empty():
            broken.append(name)
        meshes[name] = mesh
    if broken:
        # A torn object cannot be joined or measured, so everything needing it fails.
        results = [check_closed(meshes[n], n) for n in meshes]
        results += [result(c, "scene", False, f"not measured: {', '.join(broken)} is broken", "")
                    for c in ("contact", "overlap", "closed_mesh", "one_piece", "round_trip")]
    else:
        objects = {o["name"]: {"mesh": meshes[o["name"]], "size": _expected_size(o),
                               "holes": o.get("holes"), "organic": shapes.is_organic(o),
                               "rests_on": o.get("rests_on")} for o in plan["objects"]}
        scene = to_trimesh(_union({n: to_manifold(m) for n, m in meshes.items()}))
        scene.export(folder / "scene.stl")
        results = run_all(objects, scene, folder / "scene.stl")
        layout = check_layout(plan, fresh)
        results.append(result("layout", "scene", not layout, layout or "ok",
                              "inside its parent, clear space between neighbours"))
    damaged = []
    if any(not r["passed"] for r in results):
        for name, solid in fresh.items():
            good = trimesh.load(io.BytesIO(to_trimesh(solid).export(file_type="stl")), file_type="stl")
            m = meshes[name]
            if len(m.faces) != len(good.faces) or not np.allclose(m.bounds, good.bounds, atol=1e-3):
                damaged.append(name)
    (folder / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (folder / "checks.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results, damaged


def save_scene(plan, solids, folder):
    """Build and check in one go (used by tests)."""
    build_objects(plan, folder, {})
    return check_scene(plan, folder)[0]
