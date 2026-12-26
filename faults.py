"""Faults for --inject-fault. Each breaks the first build once. Nothing tells the
agents: they must find it themselves. The fourth fault, api, is in llm.py."""
from pathlib import Path

import numpy as np
import trimesh

NAMES = ["float", "tear", "missing", "api"]


def after_build(state, folder):
    fault = state.get("fault")
    if fault not in ("float", "tear", "missing") or state["fault_done"]:
        return ""
    state["fault_done"] = True
    lost = ""
    parts = Path(folder) / "objects"
    objects = state["plan"]["objects"]
    resting = [o["name"] for o in objects if o.get("rests_on")] or [objects[0]["name"]]

    if fault == "float":
        name = next((n for n in resting if "mug" in n), resting[-1])
        mesh = trimesh.load(parts / f"{name}.stl")
        mesh.apply_translation([0, 0, 5])
        mesh.export(parts / f"{name}.stl")
        action = f"lifted {name} by 5 mm"
    elif fault == "tear":
        name = max(resting, key=lambda n: (parts / f"{n}.stl").stat().st_size)
        mesh = trimesh.load(parts / f"{name}.stl")
        keep = np.ones(len(mesh.faces), bool)
        keep[:20] = False
        mesh.update_faces(keep)
        mesh.export(parts / f"{name}.stl")
        action = f"deleted 20 triangles from {name}"
    else:
        name = next((n for n in reversed(resting) if "mushroom" in n), resting[-1])
        state["plan"]["objects"] = [o for o in objects if o["name"] != name]
        state["built"].pop(name, None)
        (parts / f"{name}.stl").unlink()
        for h in state["history"]:  # the agents read this too, so it may not give a hint
            h["result"] = h["result"].replace(f", {name}", "").replace(f"{name}, ", "")
        lost = name
        action = f"removed {name} from the scene and the plan"
    # Printed and logged for people reading the run. Not put in the agents' history.
    print(f"    FAULT INJECTED: {action}")
    state["fault_log"] = action
    return lost
