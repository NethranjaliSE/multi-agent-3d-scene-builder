"""Prompt 2 built by hand: table with a mug on it and a cat beside it."""
import json
from pathlib import Path

import shapes as s
from checks import run_all, to_trimesh
from render import VIEWS, render

SINK = 0.1   # each object sinks 0.1 mm into what it rests on, so they fuse
BASE_H = 3
out = Path("runs/manual_prompt2")
out.mkdir(parents=True, exist_ok=True)

floor = BASE_H - SINK
solids = {
    "base": s.block(120, 80, BASE_H),
    "table": s.round_table(60, 40).translate([-25, 0, floor]),
    "mug": s.mug(14, 16).translate([-25, 0, floor + 40 - SINK]),
    "cat": s.cat(26, 24, 38).translate([32, -5, floor]),
}
objects = {
    "base": {"size": [120, 80, None], "holes": 0},
    "table": {"size": [60, 60, 40], "rests_on": "base"},
    "mug": {"holes": 1, "rests_on": "table"},
    "cat": {"organic": True, "rests_on": "base"},
}
scene_solid = None
for name, solid in solids.items():
    objects[name]["mesh"] = to_trimesh(solid)
    objects[name]["mesh"].export(out / f"{name}.stl")
    scene_solid = solid if scene_solid is None else scene_solid + solid
scene = to_trimesh(scene_solid)
scene.export(out / "scene.stl")

for view in VIEWS:
    render(scene, out / f"{view}.png", view)
results = run_all(objects, scene, out / "scene.stl")
(out / "checks.json").write_text(json.dumps(results, indent=2))
for r in results:
    print("PASS" if r["passed"] else "FAIL", r["check"], "|", r["target"], "|", r["measured"])
print(sum(r["passed"] for r in results), "of", len(results), "checks passed")
print("Pictures saved in", out)
