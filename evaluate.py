"""The final evaluation of the three setups, with a decision rule that was fixed beforehand.

    python evaluate.py               54 runs: three faults and three edits, three times per setup
    python evaluate.py --judge NAME  answer yes/no questions about the pictures of the blind test
    python evaluate.py --table       only write evaluation.md and evaluation.csv again

You can stop with Ctrl+C and start again: finished work is kept.

What counts:
  Repair     A fault is injected. Success = the final scene passes every check and has everything
             the prompt asks for.
  Edit       A finished scene is changed. Success = code measures exactly the requested change, every
             other file is byte-identical, and every check passes.
  Looks      People answer yes/no questions about scenes without knowing which setup made them.
  Cost       Money spent per successful run, and the median time.

THE RULE. A setup is out if it is clearly worse than the best one in repairs and edits together, or in
looks. "Clearly" means p < 0.05: a gap that chance alone would give less than 1 time in 20. Of the
setups that are left, the one with the lowest cost per successful run is selected.
"""
import csv
import itertools
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from statistics import median

import numpy as np
import trimesh

import compare
from run_prompts import PROMPTS, outdated

ROOT = Path("runs/evaluate/v2")
BLIND = Path("blind/comparison_hard")
SOURCE = Path("runs/p4")  # the living room that every edit starts from
SETUPS = compare.SETUPS
REPEATS = 3
FAULTS = {"float": "p2", "tear": "p2", "missing": "p5"}
EDITS = {
    "swap": PROMPTS["p8"],
    "onto": "Move the lamp onto the coffee table",
    "wider": "Make the sofa 10 mm wider",
}
QUESTIONS = {
    "h1": ["Does the windmill clearly have four sails?", "Does the house have a proper roof, the right way round?",
           "Can you see a chimney on the house?"],
    "h2": ["Does the engine have a boiler and a chimney?", "Do its wheels stand on the rails?",
           "Does the track look like a real track (two rails with cross-beams)?"],
    "h3": ["Does the snowman have a clear head and body?", "Does it wear a top hat on its head?",
           "Do both trees look like pine trees?"],
    "h4": ["Does the chair face the desk?", "Does the lamp stand on the desk, with its shade the right way up?",
           "Does the chair look like a chair (legs, seat, back)?"],
}


# ---------- runs ----------

def jobs():
    tasks = list(FAULTS) + list(EDITS)
    return [(s, t, n) for n in range(1, REPEATS + 1) for t in tasks for s in SETUPS]


def folder_of(setup, task, n):
    return ROOT / f"{setup}_{task}_{n}"


def command(setup, task, n):
    out = ["--out", str(folder_of(setup, task, n)), "--setup", setup]
    if task in FAULTS:
        return [PROMPTS[FAULTS[task]], *out, "--inject-fault", task]
    return [EDITS[task], *out, "--edit", str(SOURCE)]


def run_all():
    if not (SOURCE / "report.json").exists() or outdated(SOURCE):
        sys.exit("The edits start from runs/p4, made by this version. Make it first: python run_prompts.py p4 p8")
    todo = [j for j in jobs() if not (folder_of(*j) / "report.json").exists()]
    print(f"{len(jobs()) - len(todo)} runs are done, {len(todo)} to go")
    for i, job in enumerate(todo, 1):
        folder = folder_of(*job)
        print(f"\n===== {i} of {len(todo)}: {job[0]} {job[1]}, run {job[2]} =====", flush=True)
        extra = ["--resume", str(folder)] if (folder / "state.json").exists() else command(*job)
        subprocess.run([sys.executable, "main.py", *extra])


# ---------- measuring success without any model ----------

def named(plan, *words):
    return next((o["name"] for o in plan["objects"] if any(w in o["name"].lower() for w in words)), None)


def edit_is_right(task, folder):
    """Compare the files before and after. Returns "" or what is wrong."""
    old, new = (json.loads((f / "plan.json").read_text(encoding="utf-8")) for f in (SOURCE, folder))
    lamp, sofa, table, shelf = (named(old, *w) for w in (("lamp",), ("sofa",), ("coffee",), ("shel",)))
    may_change = {"swap": {lamp, shelf}, "onto": {lamp}, "wider": {sofa}}[task]
    names = [{o["name"] for o in p["objects"]} for p in (old, new)]
    if names[0] != names[1]:
        return f"objects added or removed: {', '.join(sorted(names[0] ^ names[1]))}"

    def path(root, name):
        return root / "objects" / f"{name}.stl"
    for name in sorted(names[0] - may_change):
        if path(SOURCE, name).read_bytes() != path(folder, name).read_bytes():
            return f"{name} was changed too"

    def boxes(name):
        return [trimesh.load(path(root, name), force="mesh") for root in (SOURCE, folder)]

    def grew(name, by):
        before, after = boxes(name)
        change = after.extents - before.extents
        return "" if (np.abs(change - by) <= 0.5).all() else f"{name} changed by {np.round(change, 1).tolist()} mm"
    if task == "wider":
        return grew(sofa, [10, 0, 0])
    if grew(lamp, [0, 0, 0]):
        return grew(lamp, [0, 0, 0])
    before, after = boxes(lamp)
    if task == "swap":
        middle = boxes(sofa)[0].bounds.mean(axis=0)[0]
        if (before.bounds.mean(axis=0)[0] - middle) * (after.bounds.mean(axis=0)[0] - middle) >= 0:
            return "the lamp is on the same side"
        return grew(shelf, [0, 0, 10])
    top = boxes(table)[0].bounds
    centre = after.bounds.mean(axis=0)
    if abs(after.bounds[0][2] - top[1][2]) > 0.31 or not (top[0][:2] <= centre[:2]).all() or not (centre[:2] <= top[1][:2]).all():
        return "the lamp does not stand on the table"
    return ""


def judge_run(setup, task, n):
    folder = folder_of(setup, task, n)
    r = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    wrong = []
    if not r["checks_total"] or r["checks_passed"] < r["checks_total"]:
        wrong.append(f"{r['checks_passed']}/{r['checks_total']} checks")
    if task in FAULTS:
        if not json.loads((folder / "state.json").read_text(encoding="utf-8")).get("fault_done"):
            wrong.append("the fault was never injected")
        elif compare.facts_met(FAULTS[task], folder) < 1:
            wrong.append("something from the prompt is missing")
    else:
        try:
            wrong += [w for w in [edit_is_right(task, folder)] if w]
        except (OSError, ValueError, KeyError) as exc:
            wrong.append(f"the edit could not be measured ({type(exc).__name__})")
    return {"setup": setup, "kind": "repair" if task in FAULTS else "edit", "task": task, "run": n,
            "success": not wrong, "problem": "; ".join(wrong), "status": r["status"], "steps": r["steps"],
            "cost": r["cost"], "tokens": r["tokens"],
            "seconds": round(r["seconds"] - r["seconds_lost_to_api_errors"], 1)}


def read_rows():
    return [judge_run(*j) for j in jobs() if (folder_of(*j) / "report.json").exists()]


# ---------- people's answers ----------

def blind_key():
    return json.loads((BLIND / "key.json").read_text(encoding="utf-8"))


def ask_judge(name):
    from PIL import Image
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", name):
        sys.exit("Use a short name with letters and digits only.")
    path = Path(f"checklist_v2_{name}.csv")
    answers = {}
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            answers = {(r["scene"], int(r["question"])): r["answer"] for r in csv.DictReader(f)}
    labels = sorted(blind_key())
    print("For each question, type y or n for scenes A to I, for example: yynyyyyny\n"
          "Judge only what you see. If you cannot tell, answer n. Please do not discuss the pictures with other judges.")
    for key, questions in QUESTIONS.items():
        mine = [label for label in labels if label.startswith(key + "-")]
        open_questions = [q for q in range(len(questions)) if any((m, q) not in answers for m in mine)]
        if not open_questions:
            continue
        picture = BLIND / f"{key}.png"
        print(f"\n{key}. The person asked for: {compare.HARD_PROMPTS[key]}")
        try:
            Image.open(picture).show()
        except OSError:
            print(f"Open this picture yourself: {picture}")
        for q in open_questions:
            while True:
                text = re.sub(r"[\s,]", "", input(f"  {questions[q]}\n  {''.join(m[-1] for m in mine)}\n  ").lower())
                if len(text) == len(mine) and set(text) <= {"y", "n"}:
                    break
                print(f"  Please type {len(mine)} letters, each y or n.")
            answers.update({(m, q): a for m, a in zip(mine, text)})
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["scene", "question", "answer"])
                writer.writerows([s, i, a] for (s, i), a in sorted(answers.items()))
    print(f"\nThank you. Saved in {path}")


def read_judges():
    """{judge: {scene: share of yes}} for judges who answered everything."""
    try:
        scenes = blind_key()
    except OSError:
        return {}
    out = {}
    for path in sorted(Path(".").glob("checklist_v2_*.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            given = {(r["scene"], int(r["question"])): r["answer"] == "y" for r in csv.DictReader(f)}
        wanted = {(s, q) for s in scenes for q in range(len(QUESTIONS[s[:2]]))}
        if set(given) != wanted:
            print(f"{path} is not complete, so it is left out.")
            continue
        out[path.stem[len("checklist_v2_"):]] = {
            s: np.mean([given[s, q] for q in range(len(QUESTIONS[s[:2]]))]) for s in scenes}
    return out


def agreement(judges):
    """How often two judges give the same answer, on average over all pairs."""
    answers = []
    for name in judges:
        with open(f"checklist_v2_{name}.csv", newline="", encoding="utf-8") as f:
            answers.append({(r["scene"], r["question"]): r["answer"] for r in csv.DictReader(f)})
    pairs = [np.mean([a[k] == b[k] for k in a]) for a, b in itertools.combinations(answers, 2)]
    return float(np.mean(pairs)) if pairs else None


# ---------- chance ----------

def chance_success(a, na, b, nb):
    """Fisher's exact test, two-sided: could a of na against b of nb be luck?"""
    total, good = na + nb, a + b

    def p(x):
        return math.comb(good, x) * math.comb(total - good, na - x) / math.comb(total, na)
    seen = p(a)
    return min(1.0, sum(p(x) for x in range(max(0, na - (total - good)), min(good, na) + 1) if p(x) <= seen * (1 + 1e-9)))


def chance_looks(one, two):
    """Exact permutation test. one and two are {prompt: [score of each scene]}.
    Scenes are only swapped between setups within the same prompt."""
    total = {0.0: 1}
    count = 1
    for k in one:
        v = np.array(one[k] + two[k])
        diffs = [round(v[list(c)].mean() - np.delete(v, list(c)).mean(), 9)
                 for c in itertools.combinations(range(len(v)), len(one[k]))]
        count *= len(diffs)
        new = {}
        for t, w in total.items():
            for d in diffs:
                key = round(t + d, 6)
                new[key] = new.get(key, 0) + w
        total = new
    seen = abs(sum(np.mean(one[k]) - np.mean(two[k]) for k in one))
    return sum(w for t, w in total.items() if abs(t) >= seen - 1e-5) / count


# ---------- the decision ----------

def summarise(rows, judges):
    looks = {}
    if judges:
        for label, folder in blind_key().items():
            setup, prompt, _ = folder.split("_")
            looks.setdefault(setup, {}).setdefault(prompt, []).append(float(np.mean([j[label] for j in judges.values()])))
    out = {}
    for s in SETUPS:
        mine = [r for r in rows if r["setup"] == s]
        good = sum(r["success"] for r in mine)

        def part(kind):
            chosen = [r["success"] for r in mine if r["kind"] == kind]
            return sum(chosen), len(chosen)
        out[s] = {"repair": part("repair"), "edit": part("edit"), "good": good, "n": len(mine),
                  "looks": looks.get(s), "look_mean": float(np.mean([np.mean(v) for v in looks[s].values()])) if looks else None,
                  "cost": sum(r["cost"] for r in mine) / good if good else float("inf"),
                  "seconds": median(r["seconds"] for r in mine) if mine else 0.0}
    return out


def decide(data):
    """Apply the rule at the top of this file. Returns (selected, reasons)."""
    reasons, left = [], list(data)
    top = max(data, key=lambda s: (data[s]["good"] / max(data[s]["n"], 1), -data[s]["cost"]))
    for s in data:
        if s == top:
            continue
        p = chance_success(data[top]["good"], data[top]["n"], data[s]["good"], data[s]["n"])
        out = p < 0.05
        reasons.append(f"Repairs and edits: {SETUPS[s]} succeeded {data[s]['good']} of {data[s]['n']} times, {SETUPS[top]} "
                       f"{data[top]['good']} of {data[top]['n']} (p = {p:.3f}): " + ("clearly worse, so it is out." if out else "no clear difference."))
        if out:
            left.remove(s)
    if all(d["looks"] for d in data.values()):
        top = max(data, key=lambda s: data[s]["look_mean"])
        for s in data:
            if s == top:
                continue
            p = chance_looks(data[top]["looks"], data[s]["looks"])
            out = p < 0.05
            reasons.append(f"Looks: {SETUPS[s]} got {data[s]['look_mean']:.0%} yes answers, {SETUPS[top]} "
                           f"{data[top]['look_mean']:.0%} (p = {p:.3f}): " + ("clearly worse, so it is out." if out else "no clear difference."))
            if out and s in left:
                left.remove(s)
    if not left:
        return None, reasons + ["Every setup is clearly worse than another one in something, so the rule selects none."]
    best = min(left, key=lambda s: data[s]["cost"])
    reasons.append("Cost per successful run of the setups that are left: "
                   + ", ".join(f"{SETUPS[s]} ${data[s]['cost']:.4f}" for s in left) + ".")
    return best, reasons


def write_tables(rows, judges):
    if not rows:
        sys.exit("There are no finished runs yet.")
    with open("evaluation.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    data = summarise(rows, judges)
    done = len(rows) == len(jobs()) and bool(judges)
    best, reasons = decide(data)
    show = [f"| {SETUPS[s]} | {d['repair'][0]} of {d['repair'][1]} | {d['edit'][0]} of {d['edit'][1]} | "
            + (f"{d['look_mean']:.0%}" if d["looks"] else "not judged yet") + f" | ${d['cost']:.4f} | {d['seconds']:.0f} s |"
            for s, d in data.items()]
    table = ["| Setup | Faults repaired | Edits exactly right | Looks right (yes answers) | Cost per successful run | Time (median) |",
             "|---|---|---|---|---|---|", *show]
    title = "Selected" if done else "Selected so far, NOT FINAL"
    out = ["# Evaluation: which setup is best?", "",
           f"**{title}: {SETUPS[best] if best else 'none'}**", "", *table, "", "## Why", "", *[f"- {r}" for r in reasons], "",
           "## The rule, fixed before the runs", "",
           "A setup is out if it is clearly worse (p < 0.05) than the best one in repairs and edits together, or in looks. "
           "Of the setups that are left, the one with the lowest cost per successful run is selected.", "",
           "## How to read this", "",
           "- **No clear difference does not mean equally good.** It means this test is too small to tell.",
           f"- {len(rows)} of {len(jobs())} runs done. {len(judges)} judge(s)"
           + (f", who gave the same answer {agreement(judges):.0%} of the time" if len(judges) > 1 else "") + ".",
           "- Repairs and edits are measured by code. No model judges them.",
           "- The missing object is also taken out of the single model's conversation, so every setup has to notice it from the prompt.",
           "- Pictures for the looks come from `compare.py --hard`, made by the same version of the code.",
           "- The faults and edits are the ones that showed the weak spots of version 1 (results_v1), and version 2 was improved with them in mind."]
    failed = [r for r in rows if not r["success"]]
    out += ["", "## Runs that failed", ""] + ([f"- {SETUPS[r['setup']]}, {r['task']}, run {r['run']}: {r['problem']}" for r in failed] or ["None."])
    out += ["", "Edits: " + "; ".join(f"{k} = \"{v}\"" for k, v in EDITS.items()) + ". Every run is in `evaluation.csv`."]
    Path("evaluation.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n" + "\n".join(table) + "\n\n" + "\n".join(f"- {r}" for r in reasons))
    print(f"\n{title}: {SETUPS[best] if best else 'none'}\nTotal cost: ${sum(r['cost'] for r in rows):.3f}. Wrote evaluation.md")
    if not judges:
        print("Nobody has judged the looks yet. Run: python evaluate.py --judge NAME")


def main():
    if "--judge" in sys.argv:
        at = sys.argv.index("--judge") + 1
        if at >= len(sys.argv):
            sys.exit("Give a name: python evaluate.py --judge NAME")
        ask_judge(sys.argv[at])
        return
    if "--table" not in sys.argv:
        try:
            run_all()
        except KeyboardInterrupt:
            print("\nStopped. Run the same command again to continue.")
    write_tables(read_rows(), read_judges())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Your answers so far are saved.")
