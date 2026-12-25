"""Prompt 1 built by hand and put through every check."""
import json
from pathlib import Path

from manifold3d import Manifold

from checks import run_all, to_trimesh

SINK = 0.1
out = Path("runs/manual_prompt1")
out.mkdir(parents=True, exist_ok=True)

base = Manifold.cube([40, 40, 3], True).translate([0, 0, 1.5])
cube = (Manifold.cube([20, 20, 20], True)
        - Manifold.cylinder(30, 5, 5, 64, True)).translate([0, 0, 3 + 10 - SINK])

objects = {
    "base": {"mesh": to_trimesh(base), "size": [40, 40, None], "holes": 0},
    "cube": {"mesh": to_trimesh(cube), "size": [20, 20, 20], "holes": 1, "rests_on": "base"},
}
scene = to_trimesh(base + cube)

for name, o in objects.items():
    o["mesh"].export(out / f"{name}.stl")
scene.export(out / "scene.stl")

results = run_all(objects, scene, out / "scene.stl")
(out / "checks.json").write_text(json.dumps(results, indent=2))
for r in results:
    print("PASS" if r["passed"] else "FAIL", r["check"], "|", r["target"], "|", r["measured"])
print(sum(r["passed"] for r in results), "of", len(results), "checks passed")
