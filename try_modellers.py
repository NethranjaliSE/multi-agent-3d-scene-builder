"""Compare how well each model writes custom shapes. Costs a few cents.

    python try_modellers.py

Results go to runs/modellers: one picture per model, and table.json.
Use them to choose MODELLERS in config.py.
"""
import json
import sys
import time
from pathlib import Path

import config
from agents import write_shape
from checks import to_trimesh
from llm import LLM, BudgetExceeded, LLMError
from render import sheet
from shapes import build_shape

OBJECTS = {
    "sailing_boat": ("a small sailing boat with a pointed hull, a mast and one triangular sail", 45, 16, 50),
    "lighthouse": ("a round lighthouse that gets narrower, with a gallery ring, a lamp room and a pointed roof", 22, 22, 65),
    "windmill": ("a tower windmill with a cap and four sails on the front", 44, 24, 55),
    "tree": ("a tree with a thick trunk and a round crown", 30, 30, 45),
    "chair": ("a wooden chair with four legs, a seat and a backrest", 20, 20, 38),
    "car": ("a small car with a cabin and four wheels, driving towards -x", 46, 22, 20),
}


def main():
    out = Path("runs/modellers")
    table = []
    for model in (config.FAST, config.CODER):
        short, pictures = model.split("/")[-1], {}
        folder = out / short
        llm = LLM(folder / "trace.jsonl", max_cost=1.0, max_tokens_total=5_000_000)
        for name, (describe, w, d, h) in OBJECTS.items():
            o = {"name": name, "shape": "custom", "args": {"width": w, "depth": d, "height": h},
                 "describe": describe, "organic": name == "tree"}
            before, start = llm.cost, time.time()
            print(f"{short}: {name}", flush=True)
            try:
                code, problems, tries = write_shape(llm, o, f"a {name}", folder, [model] * 4)
                pictures[name] = to_trimesh(build_shape({**o, "code": code}))
            except (LLMError, BudgetExceeded, ValueError) as exc:
                problems, tries = [str(exc)], 4
            table.append({"model": short, "object": name, "ok": not problems, "attempts": tries,
                          "cost": round(llm.cost - before, 5), "seconds": round(time.time() - start, 1),
                          "problems": problems})
        if pictures:
            sheet(pictures, out / f"{short}.png", columns=3)
    (out / "table.json").write_text(json.dumps(table, indent=2), encoding="utf-8")
    print(f"\n{'model':<20}{'object':<15}{'ok':<6}{'attempts':<10}{'cost':<10}seconds")
    for r in table:
        print(f"{r['model']:<20}{r['object']:<15}{'yes' if r['ok'] else 'NO':<6}{r['attempts']:<10}${r['cost']:<9}{r['seconds']}")
    print(f"Total cost: ${sum(r['cost'] for r in table):.4f}. Pictures are in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
