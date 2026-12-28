# Multi-agent 3D scene builder

Turns a text prompt into a 3D scene, saved as one clean, printable STL file.

A Qwen supervisor chooses which agent works next. Plain code builds the geometry and measures every result,
and a Qwen vision model looks at pictures of the scene. It runs on an ordinary laptop and needs no GPU.

![Every shape in the library](gallery.png)

## From a new machine to a first STL

You need Python 3.11 or newer, Git, and an [OpenRouter](https://openrouter.ai) API key.

**Windows (PowerShell)**

```powershell
git clone https://github.com/NethranjaliSE/multi-agent-3d-scene-builder.git
cd multi-agent-3d-scene-builder
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

**macOS and Linux**

```bash
git clone https://github.com/NethranjaliSE/multi-agent-3d-scene-builder.git
cd multi-agent-3d-scene-builder
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

You can make an STL now, without an API key. This builds a fixed scene and measures it:

```
python prompt2.py
```

For your own prompts, create a file called `.env` in this folder with one line. Git ignores this file.

```
OPENROUTER_API_KEY=your-key-here
```

Check the key and the models, then build a scene:

```
python check_api.py
python main.py "A cat beside a round table with a mug on it" --out runs/first
```

The scene is in `runs/first/scene.stl`. Open it in any STL viewer, or look at `runs/first/corner.png`.

## In the browser

```
python app.py
```

This opens a page on your own computer where you can describe a scene, watch the agents work, turn the finished
model, see every check and model call, change a scene, and stop and continue a run. It needs nothing extra to install.

## Commands

| Command | What it does |
|---|---|
| `python main.py "PROMPT" --out FOLDER` | Builds a scene |
| `python app.py` | Opens the same builder in the browser |
| `python main.py --resume FOLDER` | Continues a run that was stopped or killed |
| `python main.py "CHANGE" --edit FOLDER --out NEW` | Changes a finished scene. Files of objects that do not change stay identical |
| `python main.py "PROMPT" --inject-fault NAME` | Breaks the run on purpose: `float`, `tear`, `missing` or `api` |
| `python main.py "PROMPT" --setup NAME` | `full` (default), `novision`, or `single` for one model without a supervisor |
| `python run_prompts.py` | Runs the eight test prompts and the four faults |
| `python compare.py` | Compares the three setups on prompts 1 to 6 |
| `python compare.py --hard` | Compares them on scenes the shape library does not cover |
| `python evaluate.py` | Tests repairs and edits in all three setups, and selects one by a fixed rule |
| `python evaluate.py --judge NAME` | Lets a person answer yes/no questions about unlabelled scenes |
| `python try_modellers.py` | Compares how well two models write shapes |
| `python -m pytest` | Runs the tests. They need no key and no internet |

## What a run saves

| File | Content |
|---|---|
| `scene.stl` | The finished scene |
| `objects/` | One STL per object, already in its place |
| `checks.json` | The measured result of every check |
| `vision_1.png`, ... | The pictures the vision model saw |
| `trace.jsonl` | Every model call with its agent, reason, tokens, cost and time |
| `report.json` | Result, contradictions, changes and anything that still fails |
| `state.json` | Everything needed to resume, with every supervisor decision and its reason |
| `plan.json` | Shape, size and position of every object |
| `jobs/` | Code written by a model for shapes outside the library |

## How it works

| Agent | Job | Model |
|---|---|---|
| Supervisor | Chooses the next agent and gives a reason | Qwen4 35B |
| Planner | Turns the prompt into a plan | Qwen4 35B |
| Modeller | Writes code for shapes that are not in the library | Qwen3 Coder 480B, then Qwen4 35B |
| Builder | Builds only what is new, changed or damaged | none, code |
| Checker | Measures the saved files and joins them | none, code |
| Auditor | Reads the prompt again and looks for missing things | Qwen4 35B |
| Vision | Looks at pictures of the scene | Qwen3-VL 235B |
| Fixer | Changes only the plan entries that cause a problem | Qwen4 35B |

- **Routing.** The order of work is not fixed. Code only refuses impossible moves, such as finishing while a
  check fails. If the supervisor cannot answer, or makes two impossible choices in a row, code picks one step
  and marks it `FALLBACK` in the history.
- **Limits.** A run ends after 25 steps, 400,000 tokens or $0.06, whichever comes first. It then returns the
  best scene so far and lists what still fails. Change the limits in `config.py`.
- **Sandbox.** Code written by a model is never given to Python. A small interpreter (`sandbox.py`) reads it
  and knows only shapes, numbers, lists, loops and functions, so there is no command for files or the network. It runs in a
  separate process with a time limit, without the API key, that refuses sockets and files outside its job
  folder. It is not operating-system isolation like a container.

## How the setups were compared and evaluated

The question: **are several agents worth their cost?** Three setups were tested. All of them share the same shape
library, geometry checks, sandbox and limits.

| Setup | What it is |
|---|---|
| Full system | A supervisor and seven agents |
| Vision off | The same system without the vision model |
| One model | One Qwen model (Qwen4 35B) with all the tools and no supervisor |

There were three steps. Each one was added because the step before could not answer the question.

### Step 1: the comparison (`compare.py`)

Prompts 1 to 6, three times in each setup: 54 runs.

| Setup | Checks passed | Revision rounds | Cost per run | Time (median) |
|---|---|---|---|---|
| Full system | 100% | 0 | $0.0015 | 27 s |
| Vision off | 100% | 0 | $0.0008 | 16 s |
| One model | 100% | 0 | $0.0007 | 10 s |

- **Checks passed** is the share of geometry checks passed by the delivered scene.
- **Revision rounds** counts how often a scene was changed and measured again after its first check.
- Code also confirms that everything the prompt states is there, in the right number and size. Otherwise a scene that
  forgets a mushroom could still score 100%.
- The setups take turns, so a slow hour cannot hurt only one of them. Failed API calls are not counted in the time.

*Result:* no difference in quality. These prompts were too easy, because the shape library covers them.

### Step 2: harder scenes (`compare.py --hard`)

Four scenes that need shapes written by a model (a windmill and a house, a steam locomotive, a snowman between trees, and a
desk with a chair and a lamp), three times in each setup: 36 runs.

| Setup | Checks passed | Revision rounds | Cost per run | Time (median) |
|---|---|---|---|---|
| Full system | 100% | 0.08 | $0.0071 | 81 s |
| Vision off | 100% | 0.08 | $0.0081 | 99 s |
| One model | 100% | 0.08 | $0.0055 | 64 s |

*Result:* every check passed again, but the pictures were clearly not equally good. One windmill had no visible sails.
Geometry checks cannot see that, so a different test was needed.

### Step 3: the final evaluation (`evaluate.py`)

This tests what extra agents should be good at: 54 new runs, and a person looking at the scenes from step 2.

| Setup | Faults repaired | Edits exactly right | Looks right | Cost per success | Time (median) |
|---|---|---|---|---|---|
| Full system | 9 of 9 | 7 of 9 | 86% | $0.0023 | 67 s |
| Vision off | 9 of 9 | 7 of 9 | 78% | $0.0015 | 48 s |
| **One model (selected)** | **9 of 9** | **9 of 9** | **100%** | **$0.0012** | **26 s** |

- **Faults repaired.** An object is lifted, torn or removed, and nobody tells the models. It counts only if the final
  scene passes every check and nothing from the prompt is missing.
- **Edits exactly right.** Three changes to the living room of prompt 4. Code compares the files before and after: the change
  must be exact, and the files of all other objects must be identical.
- **Looks right.** One judge answered yes/no questions such as "Does the chair face the desk?" from pictures that did not
  show which setup made them.

**The rule was fixed before these runs.** A setup is dropped if it is clearly worse than the best one, which means p < 0.05: chance
alone would give such a gap less than 1 time in 20. Of the setups that are left, the one with the lowest cost per success is
selected. Repairs and edits use Fisher's exact test, and looks use a permutation test within each prompt.

### Conclusion

**On these scenes the extra agents were not worth their cost.** One model did at least as well for about half the money.
This does not prove that one model is better than the full system: the gaps in repairs and edits (p = 0.49) and in looks
(p = 0.20) could be luck. Only the setup without vision was clearly worse, and only in looks (p = 0.016).

Limits of this evaluation: few runs, one judge, simple scenes, and pictures made before the last fixes to editing and
vision. In the four runs that failed, the lamp was made smaller although it should only move (full system, twice), and with
vision off, a lamp stayed on the same side and a sofa became deeper.

### Repeat it

```
python run_prompts.py              # makes runs/p4, which the edits start from
python compare.py                  # step 1
python compare.py --hard           # step 2, also makes the unlabelled pictures
python evaluate.py                 # step 3
python evaluate.py --judge NAME    # one person answers the yes/no questions
python evaluate.py --table         # writes evaluation.md again
```

All of this together cost less than $0.50. Every command can be stopped and started again. The numbers of every run are in
`comparison.csv`, `comparison_hard.csv` and `evaluation.csv`, and the full tables are in [comparison.md](comparison.md),
[comparison_hard.md](comparison_hard.md) and [evaluation.md](evaluation.md).

## Where to find the results

| What | Where |
|---|---|
| The eight prompts | `runs/p1` to `runs/p8` |
| The four faults | `runs/fault_float`, `fault_tear`, `fault_missing` and `fault_api` |
| How a fault was caught and fixed | `history` in that run's `state.json`. The failed calls of `fault_api` are in its `trace.jsonl` |
| Vision leading to a correction | `runs/custom2`: vision says that the boat cannot be recognised, and it is modelled again |
| A contradiction being reported | `runs/p7/report.json` |
| Design choices, a dropped design and what still fails | [DESIGN.pdf](DESIGN.pdf) |
| Models and tools with their licences | [LICENSES.md](LICENSES.md) |

## If something goes wrong

| Problem | What to do |
|---|---|
| `OPENROUTER_API_KEY is missing` | Create `.env` as shown above, in this folder |
| HTTP 404 for a model | OpenRouter has retired it. Choose another open-weight Qwen model in `config.py` |
| HTTP 402 | The key has no credit left |
| The run stopped or the connection dropped | `python main.py --resume FOLDER` |
| `already holds a run` | Use `--resume`, or another `--out` folder |
| The page says "This browser cannot show 3D" | Turn on graphics acceleration in the browser settings, or use another browser such as Edge. The STL can still be downloaded |
