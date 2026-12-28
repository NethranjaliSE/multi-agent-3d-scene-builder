"""Fill in the blind test quickly:  python score_blind.py   (or --big for the large scenes)

Opens each picture and asks for one score per scene, from 1 (not recognisable) to
5 (clearly what was asked). You can stop with Ctrl+C: finished pictures are kept.
"""
import csv
import subprocess
import sys

import compare
from PIL import Image

BIG = "--big" in sys.argv
compare.use_big() if BIG else compare.use_hard()


def ask(key, labels):
    print(f"\n{key}: {compare.PROMPTS[key]}")
    letters = " ".join(label.split("-")[1] for label in labels)
    while True:
        text = input(f"Scores for {letters}, for example {' '.join('3' for _ in labels)}: ")
        scores = text.replace(",", " ").split()
        if len(scores) == 1 and len(scores[0]) == len(labels):
            scores = list(scores[0])  # typed without spaces
        if len(scores) == len(labels) and all(s in "12345" and len(s) == 1 for s in scores):
            return scores
        print(f"Please type {len(labels)} numbers from 1 to 5.")


def main():
    with open(compare.SCORES, newline="", encoding="utf-8-sig") as f:
        rows = [row.replace(";", ",").strip().split(",") for row in f if row.strip()]
    head, rows = rows[0], [[r[0], r[1] if len(r) > 1 else ""] for r in rows[1:]]
    print("Judge only what you see: is everything from the prompt there, and would a stranger recognise it?")
    for key in compare.KEYS:
        mine = [r for r in rows if r[0].startswith(key + "-")]
        if not mine or all(r[1] for r in mine):
            continue
        try:
            Image.open(compare.blind_folder() / f"{key}.png").show()
        except OSError:
            print(f"Open this picture yourself: {compare.blind_folder() / (key + '.png')}")
        for row, score in zip(mine, ask(key, [r[0] for r in mine])):
            row[1] = score
        with open(compare.SCORES, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head] + rows)
    print("\nAll scenes are scored.")
    subprocess.run([sys.executable, "compare.py", "--big" if BIG else "--hard", "--table"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Finished pictures are saved.")
