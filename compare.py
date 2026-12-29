"""The comparison: prompts 1 to 6, three times each, in three setups (54 runs).

    python compare.py            run what is missing, then write the tables
    python compare.py --table    only write the tables from the runs that exist
    python compare.py --hard     the same for four scenes that the shape library does not cover (36 runs)
    python compare.py --big      the same for three large scenes with 6 to 9 custom objects (27 runs)

You can stop it with Ctrl+C at any time and start it again: finished runs are kept and an
interrupted run continues where it stopped. Results go to comparison.md and comparison.csv, or to
the same names with _hard or _big. The results of version 1 of the system are in results_v1.

--hard and --big also make pictures for a blind test: all scenes of one prompt side by side, in a random
order, without saying which setup made them. Give the scores with: python score_blind.py (or --big).
"""
import csv
import itertools
import json
import random
import subprocess
import sys
from pathlib import Path
from statistics import mean, median

import trimesh

from render import sheet
from run_prompts import PROMPTS as MAIN_PROMPTS

PROMPTS = dict(MAIN_PROMPTS)

SETUPS = {"full": "Full system", "novision": "Full system, vision off", "single": "One model, no supervisor"}
KEYS = ["p1", "p2", "p3", "p4", "p5", "p6"]
REPEATS = 3
ROOT = Path("runs/compare/v2")
SCORES = "blind_scores_v2.csv"
NAME = "comparison"
TITLE = "Comparison"
INTRO = "Prompts 1 to 6"

HARD_PROMPTS = {
    "h1": "A windmill with four sails beside a small house with a chimney, on a 120 x 80 mm base",
    "h2": "A steam locomotive 80 mm long standing on a straight piece of railway track",
    "h3": "A snowman 50 mm tall wearing a top hat, standing between two pine trees, on a 100 x 60 mm base",
    "h4": "A desk with a chair in front of it and a table lamp on the desk, on a 100 x 80 mm base",
}

# Large scenes, where objects can be modelled side by side. Chosen before any run was made.
BIG_PROMPTS = {
    "b1": "A playground on a 180 x 140 mm base: a slide, a swing, a seesaw, a climbing frame, a bench and a tree",
    "b2": "A harbour on a 190 x 150 mm base: a lighthouse, a sailing boat, a crane, a fishing hut, an anchor and two barrels",
    "b3": "A kitchen on a 190 x 150 mm base: a fridge, an oven, a sink, a dining table with four chairs around it, and a plant in a pot",
}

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
    "h1": [(("mill",), 1, None), (("house", "cottage"), 1, None), (("base",), 1, [120, 80, None])],
    "h2": [(("loco", "train", "engine"), 1, "80 long"), (("track", "rail"), 1, None)],
    "h3": [(("snowman",), 1, [None, None, 50]), (("tree", "pine"), 2, None), (("base",), 1, [100, 60, None])],
    "h4": [(("desk",), 1, None), (("chair",), 1, None), (("lamp",), 1, None), (("base",), 1, [100, 80, None])],
    "b1": [(("slide",), 1, None), (("swing",), 1, None), (("seesaw", "see_saw"), 1, None), (("climb", "frame"), 1, None),
           (("bench",), 1, None), (("tree",), 1, None), (("base",), 1, [180, 140, None])],
    "b2": [(("lighthouse",), 1, None), (("boat",), 1, None), (("crane",), 1, None), (("hut", "shed"), 1, None),
           (("anchor",), 1, None), (("barrel",), 2, None), (("base",), 1, [190, 150, None])],
    "b3": [(("fridge",), 1, None), (("oven", "stove"), 1, None), (("sink",), 1, None), (("table",), 1, None),
           (("chair",), 4, None), (("plant", "pot"), (1, 2), None), (("base",), 1, [190, 150, None])],
}


def use_hard():
    """Switch this script to the harder scenes."""
    global KEYS, ROOT, NAME, TITLE, INTRO
    KEYS, ROOT, NAME = list(HARD_PROMPTS), Path("runs/compare/v2_hard"), "comparison_hard"
    TITLE = "Comparison on scenes outside the shape library"
    INTRO = "Four prompts that need shapes written by a model"
    PROMPTS.update(HARD_PROMPTS)


def use_big():
    """Switch this script to the large scenes."""
    global KEYS, ROOT, NAME, TITLE, INTRO, SCORES
    KEYS, ROOT, NAME, SCORES = list(BIG_PROMPTS), Path("runs/compare/v2_big"), "comparison_big", "blind_scores_big.csv"
    TITLE = "Comparison on large scenes"
    INTRO = "Three prompts with 6 to 9 objects that need shapes written by a model"
    PROMPTS.update(BIG_PROMPTS)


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
        ok = len(names) in (count if isinstance(count, tuple) else (count,))  # a plant and its pot may be one thing or two
        if ok and size:
            real = trimesh.load(folder / "objects" / f"{names[0]}.stl", force="mesh").extents
            if size == "80 long":  # may point along x or along y
                ok = abs(max(real[:2]) - 80) <= 0.501
            else:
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


# ---------- blind test ----------

def blind_folder():
    return Path("blind") / NAME


def make_blind_test():
    """One picture per prompt with its scenes in random order. The key is kept apart."""
    out = blind_folder()
    if (out / "key.json").exists():
        return
    done = [j for j in jobs() if (folder_of(*j) / "report.json").exists()]
    if len(done) < len(jobs()):
        return
    out.mkdir(parents=True, exist_ok=True)
    shuffle, key = random.Random(2026), {}
    for k in KEYS:
        mine = [j for j in done if j[1] == k and (folder_of(*j) / "scene.stl").exists()]
        shuffle.shuffle(mine)
        labels = {f"{k}-{chr(65 + i)}": j for i, j in enumerate(mine)}
        key.update({label: folder_of(*j).name for label, j in labels.items()})
        if labels:
            sheet({label: trimesh.load(folder_of(*j) / "scene.stl", force="mesh") for label, j in labels.items()},
                  out / f"{k}.png", columns=3, size=420)
    with open(SCORES, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["scene", "score 1 to 5"])
        writer.writerows([label, ""] for label in key)
    (out / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    print(f"\nBlind test: look at the pictures in {out} and give every scene 1 (not recognisable) to 5 "
          f"(clearly what was asked).\nDo not open key.json first. Run: python score_blind.py{' --big' if NAME == 'comparison_big' else ''}")


def blind_scores():
    """Score per run folder, or nothing if the test is not filled in completely."""
    try:
        key = json.loads((blind_folder() / "key.json").read_text(encoding="utf-8"))
        with open(SCORES, newline="", encoding="utf-8-sig") as f:
            text = f.read().replace(";", ",").splitlines()[1:]  # Excel may write semicolons
        given = {row[0].strip(): float(row[1]) for row in csv.reader(text) if len(row) > 1 and row[1].strip()}
    except (OSError, ValueError):
        return {}
    if set(given) != set(key) or not all(1 <= v <= 5 for v in given.values()):
        if given:
            print(f"{SCORES} is not complete, or has a score outside 1 to 5, so it is left out.")
        return {}
    return {key[label]: score for label, score in given.items()}


def write_tables(rows):
    if not rows:
        sys.exit("There are no finished runs yet.")
    scores = blind_scores()
    if scores:  # a run without any scene is not in the pictures and gets the lowest score
        for row in rows:
            row["blind_score"] = scores.get(folder_of(row["setup"], row["prompt"], row["run"]).name, 1.0)
    with open(f"{NAME}.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    head = ("runs", "all checks and facts right", "checks passed", "prompt facts met", "revision rounds",
            "cost per run", "tokens per run", "time per run (median)") + (("blind score (1 to 5)",) if scores else ())

    def line(label, part):
        perfect = sum(r["share_passed"] == 1 and r["facts_met"] == 1 and r["status"] == "finished" for r in part)
        return (f"| {label} | {len(part)} | {perfect} of {len(part)} | {mean(r['share_passed'] for r in part):.1%} | "
                f"{mean(r['facts_met'] for r in part):.1%} | {mean(r['revision_rounds'] for r in part):.2f} | "
                f"${mean(r['cost'] for r in part):.4f} | {mean(r['tokens'] for r in part):,.0f} | "
                f"{median(r['seconds_without_api_errors'] for r in part):.0f} s |"
                + (f" {mean(r['blind_score'] for r in part):.2f} |" if scores else ""))
    rule = "|" + "---|" * (len(head) + 1)
    out = [f"# {TITLE}", "", f"{INTRO}, {REPEATS} runs each per setup. {len(rows)} of {len(jobs())} runs done. "
           f"Written by `compare.py`; every run is in `{NAME}.csv`.", "",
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
    if scores:
        out.append("- **Blind score**: given by a person from pictures that did not say which setup made them.")
        from evaluate import chance_looks
        marks = {s: {k: [r["blind_score"] for r in rows if r["setup"] == s and r["prompt"] == k] for k in KEYS} for s in SETUPS}
        if all(len(v) == REPEATS for m in marks.values() for v in m.values()):
            for a, b in itertools.combinations(SETUPS, 2):
                out.append(f"- **Chance**, {SETUPS[a]} against {SETUPS[b]}: p = {chance_looks(marks[a], marks[b]):.3f}. "
                           "Below 0.05 would be a clear difference in blind scores.")
    if KEYS[0] not in MAIN_PROMPTS:
        out += ["", "Prompts:", ""] + [f"- {k}: {PROMPTS[k]}" for k in KEYS]
    Path(f"{NAME}.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n" + "\n".join(out[4:6 + len(SETUPS)]))
    print(f"\nTotal cost: ${sum(r['cost'] for r in rows):.3f}. Wrote {NAME}.md and {NAME}.csv")


if __name__ == "__main__":
    if "--hard" in sys.argv:
        use_hard()
    elif "--big" in sys.argv:
        use_big()
    if "--table" not in sys.argv:
        try:
            run_all()
        except KeyboardInterrupt:
            print("\nStopped. Run the same command again to continue.")
    if "--hard" in sys.argv or "--big" in sys.argv:
        make_blind_test()
    write_tables(read_rows())
