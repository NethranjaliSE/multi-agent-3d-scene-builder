# Comparison on scenes outside the shape library

Four prompts that need shapes written by a model, 3 runs each per setup. 36 of 36 runs done. Written by `compare.py`; every run is in `comparison_hard.csv`.

| Setup | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| Full system | 12 | 12 of 12 | 100.0% | 100.0% | 0.08 | $0.0071 | 33,833 | 81 s |
| Full system, vision off | 12 | 12 of 12 | 100.0% | 100.0% | 0.08 | $0.0081 | 36,427 | 99 s |
| One model, no supervisor | 12 | 12 of 12 | 100.0% | 100.0% | 0.08 | $0.0055 | 66,235 | 64 s |

## By prompt

| Setup and prompt | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| h1, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0077 | 31,273 | 73 s |
| h1, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0078 | 32,517 | 92 s |
| h1, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0055 | 64,341 | 134 s |
| h2, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0113 | 57,543 | 167 s |
| h2, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.33 | $0.0176 | 74,458 | 285 s |
| h2, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0099 | 82,671 | 76 s |
| h3, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.33 | $0.0056 | 27,053 | 87 s |
| h3, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0042 | 23,495 | 46 s |
| h3, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0048 | 62,193 | 50 s |
| h4, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0039 | 19,461 | 40 s |
| h4, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0028 | 15,239 | 36 s |
| h4, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.33 | $0.0018 | 55,735 | 32 s |

- **Checks passed**: the share of geometry checks passed by the delivered scene.
- **Prompt facts met**: things and sizes stated in the prompt that code finds in the scene. It stops a scene that leaves something out from scoring full marks.
- **Revision rounds**: how often the scene was changed and measured again after the first check.
- **Time**: excludes failed API calls and the waiting after them, so a bad connection does not count.

Prompts:

- h1: A windmill with four sails beside a small house with a chimney, on a 120 x 80 mm base
- h2: A steam locomotive 80 mm long standing on a straight piece of railway track
- h3: A snowman 50 mm tall wearing a top hat, standing between two pine trees, on a 100 x 60 mm base
- h4: A desk with a chair in front of it and a table lamp on the desk, on a 100 x 80 mm base
