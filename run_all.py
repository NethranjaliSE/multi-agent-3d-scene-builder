"""Makes every result again with the current code, in one go:

    python run_all.py          everything: about 180 runs, 3 to 4 hours, about $1.20
    python run_all.py --main   without the large scenes: about 156 runs, 2 hours, about $0.50

Stop it with Ctrl+C whenever you like and start it again later: finished runs are kept.
"""
import subprocess
import sys

STEPS = [("The eight prompts and the four faults", ["run_prompts.py"]),
         ("Comparison on prompts 1 to 6", ["compare.py"]),
         ("Comparison on scenes outside the shape library", ["compare.py", "--hard"]),
         ("Faults and edits", ["evaluate.py"]),
         ("Comparison on large scenes", ["compare.py", "--big"])]


def main():
    steps = STEPS[:-1] if "--main" in sys.argv else STEPS
    for i, (title, command) in enumerate(steps, 1):
        print(f"\n########## {i} of {len(steps)}: {title} ##########", flush=True)
        if subprocess.run([sys.executable, *command]).returncode:
            sys.exit(f"\n{' '.join(command)} stopped with a problem, see above. Run the same command again to continue.")
    print("\nAll done. Now judge the pictures: python evaluate.py --judge NAME")
    if "--main" not in sys.argv:
        print("and the large scenes: python score_blind.py --big")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue.")
