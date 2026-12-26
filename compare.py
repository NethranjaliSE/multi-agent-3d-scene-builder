"""The comparison: prompts 1 to 6, three times each, in three setups (54 runs).

    python compare.py            run what is missing, then write the tables
    python compare.py --table    only write the tables from the runs that exist

You can stop it with Ctrl+C at any time and start it again: finished runs are kept and an
interrupted run continues where it stopped. Results go to comparison.md and comparison.csv.
"""
import csv
import json
import subprocess
import sys
from pathlib import Path
from statistics import mean, median

import trimesh

from run_prompts import PROMPTS

SETUPS = {"full": "Full system", "novision": "Full system, vision off", "single": "One model, no supervisor"}
KEYS = ["p1", "p2", "p3", "p4", "p5", "p6"]
REPEATS = 3
ROOT = Path("runs/compare")

# What each prompt states, so a scene that leaves something out cannot score full marks.
# (words that identify the thing, how many, size [x, y, z] with None where not stated)
FACTS = {
    "p1": [(("cube", "block"), 1, [20, 20, 20]), (("base",), 1, [40, 40, None])],
    "p2": [(("table",), 1, [60, 60, 40]), (("mug",), 1, None), (("cat",), 1, None), (("base",), 1, [120, 80, None])],
    "p3": [(("stair", "step"), 1, [30, 80, None])],
    "p4": [(("sofa",), 1, None), (("coffee",), 1, None), (("lamp",), 1, None), (("shelf", "shelves"), 1, None),
           (("base",), 1, [150, 120, None])],
    "p5": [(("rabbit",), 1, None), (("log",), 1, None), (("mushroom",), 3, None)],
    "p6": [(("gate", "castle"), 1, None)],
}


def facts_met(key, folder):
    """Share of the prompt's stated things that are present in the right number and size."""
    try:
        plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0.0
    met = 0
    for words, count, size in FACTS[key]:
        names = [o["name"] for o in plan["objects"] if any(w in o["name"].lower() for w in words)]
        if not names:  # a different name, but the right library shape
            names = [o["name"] for o in plan["objects"] if o["shape"] != "custom"
                     and any(w in o["shape"] for w in words)]
        ok = len(names) == count
        if ok and size:
            real = trimesh.load(folder / "objects" / f"{names[0]}.stl", force="mesh").extents
            ok = all(want is None or abs(want - got) <= 0.501 for want, got in zip(size, real))
        met += ok
    return met / len(FACTS[key])


def jobs():
    # One round of every setup at a time, so a slow hour does not hit only one setup.
    return [(s, k, n) for n in range(1, REPEATS + 1) for k in KEYS for s in SETUPS]


def folder_of(setup, key, n):
    return ROOT / f"{setup}_{key}_{n}"


def run_all():
    todo = [j for j in jobs() if not (folder_of(*j) / "report.json").exists()]
    print(f"{len(jobs()) - len(todo)} runs are done, {len(todo)} to go")
    for i, (setup, key, n) in enumerate(todo, 1):
        folder = folder_of(setup, key, n)
        print(f"\n===== {i} of {len(todo)}: {setup} {key}, run {n} =====", flush=True)
        extra = (["--resume", str(folder)] if (folder / "state.json").exists()
                 else [PROMPTS[key], "--out", str(folder), "--setup", setup])
        subprocess.run([sys.executable, "main.py", *extra])


def read_rows():
    rows = []
    for setup, key, n in jobs():
        folder = folder_of(setup, key, n)
        if not (folder / "report.json").exists():
            continue
        r = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        total = r["checks_total"]
        rows.append({"setup": setup, "prompt": key, "run": n, "status": r["status"],
                     "checks_passed": r["checks_passed"], "checks_total": total,
                     "share_passed": round(r["checks_passed"] / total, 4) if total else 0.0,
                     "facts_met": round(facts_met(key, folder), 4),
                     "revision_rounds": r["revision_rounds"], "steps": r["steps"], "tokens": r["tokens"],
                     "cost": r["cost"], "seconds": r["seconds"],
                     "seconds_without_api_errors": round(r["seconds"] - r["seconds_lost_to_api_errors"], 1)})
    return rows


def write_tables(rows):
    if not rows:
        sys.exit("There are no finished runs yet.")
    with open("comparison.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    head = ("runs", "all checks and facts right", "checks passed", "prompt facts met", "revision rounds",
            "cost per run", "tokens per run", "time per run (median)")

    def line(label, part):
        perfect = sum(r["share_passed"] == 1 and r["facts_met"] == 1 and r["status"] == "finished" for r in part)
        return (f"| {label} | {len(part)} | {perfect} of {len(part)} | {mean(r['share_passed'] for r in part):.1%} | "
                f"{mean(r['facts_met'] for r in part):.1%} | {mean(r['revision_rounds'] for r in part):.2f} | "
                f"${mean(r['cost'] for r in part):.4f} | {mean(r['tokens'] for r in part):,.0f} | "
                f"{median(r['seconds_without_api_errors'] for r in part):.0f} s |")
    rule = "|" + "---|" * (len(head) + 1)
    out = ["# Comparison", "", f"Prompts 1 to 6, {REPEATS} runs each per setup. {len(rows)} of {len(jobs())} runs done. "
           "Written by `compare.py`; every run is in `comparison.csv`.", "",
           "| Setup | " + " | ".join(head) + " |", rule]
    out += [line(SETUPS[s], part) for s in SETUPS if (part := [r for r in rows if r["setup"] == s])]
    out += ["", "## By prompt", "", "| Setup and prompt | " + " | ".join(head) + " |", rule]
    out += [line(f"{k}, {SETUPS[s]}", part) for k in KEYS for s in SETUPS
            if (part := [r for r in rows if r["setup"] == s and r["prompt"] == k])]
    out += ["", "- **Checks passed**: the share of geometry checks passed by the delivered scene.",
            "- **Prompt facts met**: things and sizes stated in the prompt that code finds in the scene. "
            "It stops a scene that leaves something out from scoring full marks.",
            "- **Revision rounds**: how often the scene was changed and measured again after the first check.",
            "- **Time**: excludes failed API calls and the waiting after them, so a bad connection does not count."]
    Path("comparison.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n" + "\n".join(out[4:6 + len(SETUPS)]))
    print(f"\nTotal cost: ${sum(r['cost'] for r in rows):.3f}. Wrote comparison.md and comparison.csv")


if __name__ == "__main__":
    if "--table" not in sys.argv:
        try:
            run_all()
        except KeyboardInterrupt:
            print("\nStopped. Run the same command again to continue.")
    write_tables(read_rows())
