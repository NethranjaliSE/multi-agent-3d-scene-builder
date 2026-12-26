"""Run the eight prompts and four injected faults from the assignment.

    python run_prompts.py          everything that is not finished yet
    python run_prompts.py p3 p5    only these
    python run_prompts.py --fresh  delete the old results first, then run (also with names)
Finished runs are skipped and interrupted runs are resumed.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

PROMPTS = {
    "p1": "A 20 mm cube with a 10 mm round hole through it from top to bottom, on a 40 x 40 mm base",
    "p2": "A round table 60 mm across and 40 mm high with a mug on it, and a cat sitting beside the table, "
          "on a 120 x 80 mm base",
    "p3": "A straight staircase of ten steps, each 30 mm wide, 5 mm high and 8 mm deep, with a handrail on the left",
    "p4": "A living room on a 150 x 120 mm base: a sofa, a coffee table, a floor lamp and a bookshelf with four "
          "shelves, none of them touching",
    "p5": "A rabbit beside a hollow log, with three mushrooms in front of them",
    "p6": "A castle gatehouse with two round towers, an arch you can see through and battlements along the wall",
    "p7": "A 50 mm solid ball fully enclosed in a closed box 40 mm wide",
    "p8": "Move the lamp to the other side of the sofa and make the bookshelf 10 mm taller",
}
RUNS = {key: (key, []) for key in PROMPTS}
RUNS["p8"] = ("p8", ["--edit", "runs/p4"])
RUNS.update({"fault_float": ("p2", ["--inject-fault", "float"]), "fault_tear": ("p2", ["--inject-fault", "tear"]),
             "fault_missing": ("p5", ["--inject-fault", "missing"]), "fault_api": ("p1", ["--inject-fault", "api"])})


def main():
    fresh = "--fresh" in sys.argv
    wanted = [a for a in sys.argv[1:] if a != "--fresh"] or list(RUNS)
    unknown = [w for w in wanted if w not in RUNS]
    if unknown:
        sys.exit(f"Unknown: {unknown}. Choose from {list(RUNS)}")
    if fresh:
        for name in wanted:
            shutil.rmtree(Path("runs") / name, ignore_errors=True)
    rows = []
    for name in wanted:
        folder = Path("runs") / name
        prompt, extra = RUNS[name]
        if not (folder / "report.json").exists():
            print(f"\n===== {name} =====", flush=True)
            if name == "p8" and not Path("runs/p4/report.json").exists():
                print("p8 edits p4, so run p4 first")
                continue
            command = [sys.executable, "main.py"]
            command += (["--resume", str(folder)] if (folder / "state.json").exists()
                        else [PROMPTS[prompt], "--out", str(folder), *extra])
            subprocess.run(command)
        if (folder / "report.json").exists():
            rows.append((name, json.loads((folder / "report.json").read_text(encoding="utf-8"))))
        else:
            print(f"{name} did NOT finish. Run the same command again to resume it.")
    print(f"\n{'run':<15}{'status':<10}{'checks':<9}{'issues':<8}{'steps':<7}{'fixes':<7}cost")
    for name, r in rows:
        print(f"{name:<15}{r['status']:<10}{str(r['checks_passed']) + '/' + str(r['checks_total']):<9}"
              f"{len(r['open_issues']):<8}{r['steps']:<7}{r['revision_rounds']:<7}${r['cost']:.4f}")
    print(f"Total cost: ${sum(r['cost'] for _, r in rows):.4f}")
    same = [f.stem for f in Path("runs/p4/objects").glob("*.stl")
            if (g := Path("runs/p8/objects") / f.name).exists() and f.read_bytes() == g.read_bytes()]
    if Path("runs/p8/report.json").exists():
        print("Prompt 8, files identical to prompt 4:", ", ".join(sorted(same)) or "none")


if __name__ == "__main__":
    main()
