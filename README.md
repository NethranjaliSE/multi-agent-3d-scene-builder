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
| `python run_all.py` | Makes every result again: prompts, faults, comparisons and evaluation |
| `python run_prompts.py` | Runs the eight test prompts and the four faults |
| `python show_trace.py FOLDER` | Shows every step and every model call of a finished run |
| `python run_prompts.py extra` | Runs four more prompts, three of them with contradictions |
| `python compare.py` | Compares the three setups on prompts 1 to 6 |
| `python compare.py --hard` | Compares them on scenes the shape library does not cover |
| `python compare.py --big` | Compares them on large scenes with 6 to 9 custom objects |
| `python score_blind.py --big` | Lets a person score unlabelled pictures of the large scenes |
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
| `vision_1.png`, ... | The pictures of the scene that the vision model saw |
| `choice_NAME_1.png`, `closeup_NAME_1.png` | Two versions of a shape that vision compared, and a shape that was sent back for repair |
| `trace.jsonl` | Every model call with its agent, reason, tokens, cost and time |
| `report.json` | Result, every number of the prompt with its measurement, contradictions, and anything that still fails |
| `state.json` | Everything needed to resume, with every supervisor decision and its reason |
| `plan.json` | Shape, size and position of every object |
| `jobs/` | Code written by a model for shapes outside the library |

## How it works

| Agent | Job | Model |
|---|---|---|
| Supervisor | Chooses the next steps and gives a reason for each | Qwen4 35B |
| Planner | Turns the prompt into a plan | Qwen4 35B |
| Modeller | Writes code for shapes that are not in the library, several objects at the same time | Qwen3 Coder 480B and Qwen4 35B |
| Builder | Builds only what is new, changed or damaged | none, code |
| Checker | Measures the saved files and joins them | none, code |
| Auditor | Reads the prompt again and looks for missing things | Qwen4 35B |
| Vision | Looks at pictures of the scene, and picks the better of two versions of a new shape | Qwen3-VL 235B |
| Fixer | Changes only the plan entries that cause a problem | Qwen4 35B |

- **Routing.** The order of work is not fixed. The supervisor may choose up to five steps in one answer. When something
  unexpected happens, such as a failed check, the rest of its list is dropped and it is asked again. Code only refuses
  impossible moves, such as finishing while a check fails. If the supervisor cannot answer, or makes two impossible
  choices in a row, code picks one step and marks it `FALLBACK` in the history.
- **New shapes.** Two different models write each shape side by side, and vision picks the better one from close-up pictures.
  If vision later says that a shape looks wrong, its words and a picture go straight to the modeller. The repaired shape is
  used only if vision prefers it to the old one.
- **Numbers in the prompt.** Code (`measures.py`) finds every length in the prompt, sets it in the plan and has it measured.
  `report.json` lists each one with the result. A number that code cannot place with certainty is listed as not measured.
- **Contradictions.** When stated sizes cannot all be true, code changes as little as possible and reports it: a ball larger
  than its box, a hole wider than its cube, objects that do not fit on their base, or a scene above 200 mm.
- **Edits.** Code compares the plan before and after (`edits.py`) and refuses changes that nobody asked for.
- **Limits.** A run ends after 25 steps, 400,000 tokens, $0.10 or four refused repairs in a row. It then returns the
  best scene so far and lists what still fails. Change the limits in `config.py`.
- **Sandbox.** Code written by a model is never given to Python. A small interpreter (`sandbox.py`) reads it
  and knows only shapes, numbers, lists, loops and functions, so there is no command for files or the network. It runs in a
  separate process with a time limit, without the API key, that refuses sockets and files outside its job
  folder. It is not operating-system isolation like a container.

## Version 2: what changed and why

In my first version, one model did as well as the full system for half the money. Looking for the reason, I found that
information was lost between the agents and that the work was done one step at a time.

| Weak spot of version 1 | Version 2 |
|---|---|
| The modeller never heard what vision had said about a shape | It gets the words of vision and a close-up picture |
| The modeller did not know what stood around its object, and a chair faced away from its desk | It is told what is around it. The plan alone decides which way things face |
| Objects were modelled one after the other | One modeller per object, at the same time. Vision and auditor also work at the same time |
| The supervisor was asked before every step, and often only one step was possible | It may choose several steps in one answer, and is told what is possible |
| Edits changed more than was asked | The same rule for every setup, checked by code |
| The planner decided which sizes were checked | Code reads the numbers from the prompt itself |

Everything that is not teamwork (numbers, contradictions, edit rules, instructions about direction) is the same for the
single model, so the comparison stays fair.

| Full system | Version 1 | Version 2 |
|---|---|---|
| Edits exactly right | 7 of 9 | **9 of 9** |
| Prompts 1 to 6 | $0.0015, 27 s | **$0.0013, 22 s** |
| Repairs and edits, time | 67 s | **31 s** |
| Scenes with new shapes | **$0.0071, 81 s** | $0.0124, 98 s |

New shapes cost more, because two models write each one. All results of version 1 are in [results_v1](results_v1).

## How the setups were compared and evaluated

The question: **are several agents worth their cost?** Three setups were tested. All of them share the same shape
library, geometry checks, sandbox and limits.

| Setup | What it is |
|---|---|
| Full system | A supervisor and seven agents |
| Vision off | The same system without the vision model |
| One model | One Qwen model (Qwen4 35B) with all the tools and no supervisor |

### Step 1: the comparison (`compare.py`)

The same prompts, three times in each setup. "New shapes" are scenes that the shape library does not cover, such as a windmill
or a locomotive. "Large" scenes have 6 to 9 objects that a model must write, such as a playground, a harbour and a kitchen.

| Setup | Checks passed | Revision rounds | Cost per run | Time (median) |
|---|---|---|---|---|
| **Prompts 1 to 6**, 18 runs each | | | | |
| Full system | 100% | 0 | $0.0013 | 22 s |
| Vision off | 100% | 0.06 | $0.0011 | 27 s |
| One model | 100% | 0 | $0.0007 | 15 s |
| **New shapes**, 12 runs each | | | | |
| Full system | 100% | 0.50 | $0.0124 | 98 s |
| Vision off | 100% | 0.17 | $0.0092 | 92 s |
| One model | 100% | 0.08 | $0.0037 | 74 s |
| **Large scenes**, 9 runs each | | | | |
| Full system | 100% | 0.33 | $0.0262 | 205 s |
| Vision off | 100% | 0 | $0.0142 | 111 s |
| One model | 100% | 0.44 | $0.0058 | 132 s |

- **Checks passed** is the share of geometry checks passed by the delivered scene.
- **Revision rounds** counts how often a scene was changed and measured again after its first check.
- Code also confirms that everything the prompt states is there, in the right number and size. One run missed this: in a
  locomotive scene, the full system merged the track into the base.
- One run of the single model reached the limit of 25 steps. Its scene still passed every check.
- The setups take turns, so a slow hour cannot hurt only one of them. Failed API calls are not counted in the time.

*Result:* the checks cannot separate the setups. Every setup repairs its scene until the checks pass. So two more questions
were needed: does it repair and edit correctly, and does it look right?

### Step 2: the evaluation (`evaluate.py` and `score_blind.py`)

| Setup | Faults repaired | Edits exactly right | Looks right | Large scenes, score 1 to 5 | Cost per success | Time (median) |
|---|---|---|---|---|---|---|
| Full system | 9 of 9 | 9 of 9 | 92% | 4.56 | $0.0017 | 31 s |
| Vision off | 9 of 9 | 9 of 9 | 75% | 4.44 | $0.0015 | 32 s |
| **One model (selected)** | **9 of 9** | **9 of 9** | **97%** | **4.67** | **$0.0007** | **17 s** |

- **Faults repaired.** An object is lifted, torn or removed, and nobody tells the models. It counts only if the final
  scene passes every check and nothing from the prompt is missing.
- **Edits exactly right.** Three changes to the living room of prompt 4. Code compares the files before and after: the change
  must be exact, and the files of all other objects must be identical.
- **Looks right.** Yes/no questions about the scenes with new shapes, such as "Does the chair face the desk?".
- **Score 1 to 5.** How many of the requested things can be recognised in a large scene.
- **I judged the pictures myself.** They did not show which setup made them.
- **Cost per success and time** are from the 18 repairs and edits.

**The rule was fixed before the runs.** A setup is dropped if it is clearly worse than the best one in repairs and edits, or in
"looks right". Clearly means p < 0.05: chance alone would give such a gap less than 1 time in 20. Of the setups that are left,
the one with the lowest cost per success is selected. Repairs and edits use Fisher's exact test, and looks use a permutation
test within each prompt. The score of the large scenes is extra and not part of the rule.

### Conclusion

**No, the extra agents were not worth their cost on these scenes.** One model did as well as I could measure for 22% to 54% of
the money of the full system, and it was faster. No gap in looks is clear: against the full system p = 0.60, against vision off p = 0.11, and in
the large scenes p = 1.0 and 0.55.

I expected the full system to win on large scenes, where it models objects at the same time. It did not: writing every shape
twice costs more, and a round takes as long as its slowest shape. My reading is that the measuring code does most of the work,
and all setups share it. The single model also sees its plan, its code and the pictures together, so nothing is lost on the way.

Limits of this evaluation:

- Few runs, and I was the only judge. "No clear difference" does not mean equally good.
- Version 2 was improved with the same faults and edits in mind that it is tested on.
- Four small fixes came after the runs. Two concern the results: a repaired shape of the single model did not reach its equal
  copies, which cost it extra steps and the run that hit the limit, and a pot with a plant may now count as one object or two. The
  other two: objects are lowered until they really touch uneven ground, which was the cause of the locomotive case, and
  a field that the planner put in the wrong place no longer costs an attempt. The runs were not repeated.

### Repeat it

```
python run_all.py                  # prompts, faults, all comparisons, and evaluation
python evaluate.py --judge NAME    # one person answers the yes/no questions
python evaluate.py --table         # writes evaluation.md again
python score_blind.py --big        # one person scores the large scenes
```

This cost about $0.90 and took about 4 hours. Every command can be stopped and started again. The full tables are in
[comparison.md](comparison.md), [comparison_hard.md](comparison_hard.md), [comparison_big.md](comparison_big.md) and
[evaluation.md](evaluation.md), and the numbers of every run are in the `.csv` files next to them.

## Where to find the results

| What | Where |
|---|---|
| The eight prompts | `runs/p1` to `runs/p8` |
| The four faults | `runs/fault_float`, `fault_tear`, `fault_missing` and `fault_api` |
| **The trace of each fault being caught and fixed** | [FAULTS.md](FAULTS.md). It is written from `state.json` (steps) and `trace.jsonl` (model calls) of each run |
| Vision leading to a correction | `runs/fault_missing`: vision sees two mushrooms instead of three. `runs/custom2` (version 1): vision cannot recognise the boat, and it is modelled again |
| Contradictions being reported | `runs/p7`, `runs/x1`, `runs/x3` and `runs/x4`, in `report.json` |
| A run that reached its limit | `runs/custom1` (version 1): the best scene is delivered, and the report says what still fails |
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
