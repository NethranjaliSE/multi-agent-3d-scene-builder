# The four faults: how each one was caught and fixed

Written by `python show_trace.py --faults` from the saved runs. The steps come from `state.json` and the model calls from `trace.jsonl` in the folder of each run. The agents are never told that something was broken.

## float

Lifts the mug of prompt 2 by 5 mm. Run: [`runs/fault_float`](runs/fault_float)

> A round table 60 mm across and 40 mm high with a mug on it, and a cat sitting beside the table, on a 120 x 80 mm base

| Step | Agent | What happened | |
|---|---|---|---|
| 1 | planner | Planned objects: base, table, mug_1, cat. Layout is valid. |  |
| 2 | builder | Built base, table, mug_1, cat; 0 object(s) left untouched. |  |
|  | **the fault** | lifted mug_1 by 5 mm | **fault** |
| 3 | **checker** | 20 of 23 checks passed. Failed: contact on mug_1 on table (4.9); one_piece on scene (2); round_trip on runs\fault_float\scene.stl (loaded, closed: True, bodies: 2) The saved file of mug_1 does not match the plan and must be bui... | **caught** |
| 4 | **builder** | Built mug_1; 3 object(s) left untouched. | **fixed** |
| 5 | checker | 23 of 23 checks passed. |  |
| 6 | vision | Looked at vision_1.png. Saw {'base': 1, 'table': 1, 'mug_1': 1, 'cat': 1}. No issues. |  |
| 7 | auditor | Everything in the prompt is in the plan. |  |
| 8 | finish | The run is complete. |  |

<details><summary>Every model call of this run</summary>

| | Agent | Model | Reason | Result | Tokens | Cost | Time |
|---|---|---|---|---|---|---|---|
| 1 | supervisor | qwen4-35b-a3b | choose the steps from 1 | ok | 1,113 | $0.00013 | 3.2 s |
| 2 | planner | qwen4-35b-a3b | turn the prompt into a plan | ok | 2,786 | $0.00049 | 5.8 s |
| 3 | supervisor | qwen4-35b-a3b | choose the steps from 4 | ok | 3,115 | $0.00045 | 20.9 s |
| 4 | auditor | qwen4-35b-a3b | Compare the plan and built scene against the prompt: 60 mm x 40 mm round table, mug on the table, cat besid... | ok | 546 | $0.00005 | 2.1 s |
| 5 | vision | qwen3-vl-235b-a22b-instruct | Inspect the rebuilt scene for the mug placement on the table, the cat beside the table, and the overall lay... | ok | 1,479 | $0.00039 | 4.0 s |

</details>

## tear

Deletes 20 triangles from one object of prompt 2. Run: [`runs/fault_tear`](runs/fault_tear)

> A round table 60 mm across and 40 mm high with a mug on it, and a cat sitting beside the table, on a 120 x 80 mm base

| Step | Agent | What happened | |
|---|---|---|---|
| 1 | planner | Planned objects: base, table, mug_1, cat. Layout is valid. |  |
| 2 | builder | Built base, table, mug_1, cat; 0 object(s) left untouched. |  |
|  | **the fault** | deleted 20 triangles from cat | **fault** |
| 3 | **checker** | 3 of 9 checks passed. Failed: closed_mesh on cat ({'watertight': False, 'consistent': True, 'volume': 2566.426}); contact on scene (not measured: cat is broken); overlap on scene (not measured: cat is broken); closed_mesh on sc... | **caught** |
| 4 | **builder** | Built cat; 3 object(s) left untouched. | **fixed** |
| 5 | checker | 23 of 23 checks passed. |  |
| 6 | vision | Looked at vision_1.png. Saw {'base': 1, 'table': 1, 'mug_1': 1, 'cat': 1}. No issues. |  |
| 7 | auditor | Everything in the prompt is in the plan. |  |
| 8 | finish | The run is complete. |  |

<details><summary>Every model call of this run</summary>

| | Agent | Model | Reason | Result | Tokens | Cost | Time |
|---|---|---|---|---|---|---|---|
| 1 | supervisor | qwen4-35b-a3b | choose the steps from 1 | ok | 1,094 | $0.00026 | 2.1 s |
| 2 | planner | qwen4-35b-a3b | turn the prompt into a plan | ok | 2,635 | $0.00018 | 2.8 s |
| 3 | supervisor | qwen4-35b-a3b | choose the steps from 4 | ok | 3,697 | $0.00054 | 9.5 s |
| 4 | auditor | qwen4-35b-a3b | Compare base, table, mug_1, and cat against the request: 120 x 80 mm base, round table 60 mm across and 40... | ok | 595 | $0.00005 | 2.2 s |
| 5 | vision | qwen3-vl-235b-a22b-instruct | Inspect renders for correct visual intent: round table with mug on top, cat sitting beside it, sensible pro... | ok | 1,479 | $0.00039 | 2.9 s |
| 6 | supervisor | qwen4-35b-a3b | choose the steps from 8 | ok | 992 | $0.00006 | 1.5 s |

</details>

## missing

Removes one mushroom of prompt 5 from the scene and from the plan. Run: [`runs/fault_missing`](runs/fault_missing)

> A rabbit beside a hollow log, with three mushrooms in front of them

Steps 1 and 2 do not mention mushroom_3, because the fault also removes it from the history that the agents read. Otherwise the history would give the answer away.

| Before the repair (`vision_1.png`) | After the repair (`vision_2.png`) |
|---|---|
| ![two mushrooms](runs/fault_missing/vision_1.png) | ![three mushrooms](runs/fault_missing/vision_2.png) |

| Step | Agent | What happened | |
|---|---|---|---|
| 1 | planner | Planned objects: base, rabbit, hollow_log, mushroom_1, mushroom_2. Layout is valid. |  |
| 2 | builder | Built base, rabbit, hollow_log, mushroom_1, mushroom_2; 0 object(s) left untouched. |  |
|  | **the fault** | removed mushroom_3 from the scene and the plan | **fault** |
| 3 | checker | 28 of 28 checks passed. |  |
| 4 | **vision** | Looked at vision_1.png. Saw {'rabbit': 1, 'hollow_log': 1, 'mushroom_1': 1, 'mushroom_2': 1}. 1 issue(s): only two mushrooms are visible, but three were requested | **caught** |
| 5 | **auditor** | the prompt asks for 3 x mushroom but the plan has 2 | **caught** |
| 6 | **fixer** | Added mushroom_3 in front of the hollow log at x=30, y=-22, matching the other two mushrooms and leaving clear space between all three. (changed: mushroom_3; dismissed 0) | **fixed** |
| 7 | **builder** | Built mushroom_3; 5 object(s) left untouched. | **fixed** |
| 8 | checker | 35 of 35 checks passed. |  |
| 9 | vision | Looked at vision_2.png. Saw {'rabbit': 1, 'hollow_log': 1, 'mushroom': 3}. No issues. |  |
| 10 | auditor | Everything in the prompt is in the plan. |  |
| 11 | finish | The run is complete. |  |

<details><summary>Every model call of this run</summary>

| | Agent | Model | Reason | Result | Tokens | Cost | Time |
|---|---|---|---|---|---|---|---|
| 1 | supervisor | qwen4-35b-a3b | choose the steps from 1 | ok | 926 | $0.00017 | 4.2 s |
| 2 | planner | qwen4-35b-a3b | turn the prompt into a plan | ok | 2,787 | $0.00050 | 2.9 s |
| 3 | auditor | qwen4-35b-a3b | Compare the plan and scene against the prompt for anything missing, misplaced or wrongly counted | ok | 500 | $0.00007 | 1.5 s |
| 4 | vision | qwen3-vl-235b-a22b-instruct | Judge the render: does it read as a rabbit, is the log visibly hollow, are there three mushrooms in front o... | ok | 1,583 | $0.00039 | 12.8 s |
| 5 | supervisor | qwen4-35b-a3b | choose the steps from 6 | ok | 1,416 | $0.00015 | 3.6 s |
| 6 | fixer | qwen4-35b-a3b | Add a third mushroom entry to the plan (mushroom_3) as a sibling of mushroom_1 and mushroom_2: same cap/ste... | ok | 2,742 | $0.00012 | 2.7 s |
| 7 | auditor | qwen4-35b-a3b | Compare the current plan with the prompt: one rabbit, one hollow log, exactly three mushrooms in front of t... | ok | 652 | $0.00006 | 4.0 s |
| 8 | vision | qwen3-vl-235b-a22b-instruct | Look at the new renders and count the mushrooms explicitly; report whether you see 3 distinct mushrooms in... | ok | 1,592 | $0.00034 | 6.7 s |
| 9 | supervisor | qwen4-35b-a3b | choose the steps from 11 | ok | 894 | $0.00005 | 1.7 s |

</details>

## api

Makes the first two model calls fail with a rate-limit error. Run: [`runs/fault_api`](runs/fault_api)

> A 20 mm cube with a 10 mm round hole through it from top to bottom, on a 40 x 40 mm base

| Model call | Agent | Result |
|---|---|---|
| 1 | supervisor | **FAILED, waited 2 s: HTTP 429: {'message': 'injected rate limit'}** |
| 2 | supervisor | **FAILED, waited 4 s: HTTP 429: {'message': 'injected rate limit'}** |
| 3 | supervisor | **ok**, the run goes on |

| Step | Agent | What happened | |
|---|---|---|---|
| 1 | planner | Planned objects: base, cube. Layout is valid. |  |
| 2 | builder | Built base, cube; 0 object(s) left untouched. |  |
| 3 | checker | 15 of 15 checks passed. |  |
| 4 | vision | Looked at vision_1.png. Saw {'cube': 1, 'hole': 1, 'base': 1}. No issues. |  |
| 5 | auditor | Everything in the prompt is in the plan. |  |
| 6 | finish | The run is complete. |  |

<details><summary>Every model call of this run</summary>

| | Agent | Model | Reason | Result | Tokens | Cost | Time |
|---|---|---|---|---|---|---|---|
| 1 | supervisor | qwen4-35b-a3b | choose the steps from 1 | FAILED, waited 2 s: HTTP 429: {'message': 'injected rate limit'} | 0 | $0.00000 | 0.0 s |
| 2 | supervisor | qwen4-35b-a3b | choose the steps from 1 | FAILED, waited 4 s: HTTP 429: {'message': 'injected rate limit'} | 0 | $0.00000 | 0.0 s |
| 3 | supervisor | qwen4-35b-a3b | choose the steps from 1 | ok | 1,352 | $0.00029 | 8.0 s |
| 4 | planner | qwen4-35b-a3b | turn the prompt into a plan | ok | 2,438 | $0.00037 | 3.3 s |
| 5 | auditor | qwen4-35b-a3b | Compare the plan against the request 'A 20 mm cube with a 10 mm round hole through it from top to bottom, o... | ok | 508 | $0.00005 | 1.2 s |
| 6 | vision | qwen3-vl-235b-a22b-instruct | Look at the rendered views of scene.stl and report anything wrong: hole missing or not open through top and... | ok | 1,419 | $0.00036 | 4.8 s |
| 7 | supervisor | qwen4-35b-a3b | choose the steps from 6 | ok | 805 | $0.00005 | 1.1 s |

</details>
