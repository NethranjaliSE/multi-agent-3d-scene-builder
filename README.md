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

## Results

- The eight prompts and four faults: `runs/`
- The comparison: [comparison.md](comparison.md), and [comparison_hard.md](comparison_hard.md) for scenes
  outside the shape library
- Which setup was selected, and why: [evaluation.md](evaluation.md)
- Design choices, a dropped design and what still fails: `DESIGN.pdf`
- Models and tools with their licences: [LICENSES.md](LICENSES.md)

## If something goes wrong

| Problem | What to do |
|---|---|
| `OPENROUTER_API_KEY is missing` | Create `.env` as shown above, in this folder |
| HTTP 404 for a model | OpenRouter has retired it. Choose another open-weight Qwen model in `config.py` |
| HTTP 402 | The key has no credit left |
| The run stopped or the connection dropped | `python main.py --resume FOLDER` |
| `already holds a run` | Use `--resume`, or another `--out` folder |
