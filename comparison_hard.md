# Comparison on scenes outside the shape library

Four prompts that need shapes written by a model, 3 runs each per setup. 36 of 36 runs done. Written by `compare.py`; every run is in `comparison_hard.csv`.

| Setup | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| Full system | 12 | 11 of 12 | 100.0% | 95.8% | 0.50 | $0.0124 | 52,484 | 98 s |
| Full system, vision off | 12 | 12 of 12 | 100.0% | 100.0% | 0.17 | $0.0092 | 44,148 | 92 s |
| One model, no supervisor | 12 | 12 of 12 | 100.0% | 100.0% | 0.08 | $0.0037 | 62,057 | 74 s |

## By prompt

| Setup and prompt | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| h1, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0112 | 45,201 | 124 s |
| h1, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0061 | 27,737 | 130 s |
| h1, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.33 | $0.0043 | 76,775 | 102 s |
| h2, Full system | 3 | 2 of 3 | 100.0% | 83.3% | 2.00 | $0.0271 | 109,193 | 353 s |
| h2, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.67 | $0.0236 | 114,349 | 153 s |
| h2, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0064 | 93,491 | 187 s |
| h3, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0061 | 30,849 | 76 s |
| h3, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0050 | 23,998 | 92 s |
| h3, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0020 | 47,973 | 57 s |
| h4, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0051 | 24,694 | 61 s |
| h4, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0019 | 10,507 | 38 s |
| h4, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0022 | 29,989 | 31 s |

- **Checks passed**: the share of geometry checks passed by the delivered scene.
- **Prompt facts met**: things and sizes stated in the prompt that code finds in the scene. It stops a scene that leaves something out from scoring full marks.
- **Revision rounds**: how often the scene was changed and measured again after the first check.
- **Time**: excludes failed API calls and the waiting after them, so a bad connection does not count.

Prompts:

- h1: A windmill with four sails beside a small house with a chimney, on a 120 x 80 mm base
- h2: A steam locomotive 80 mm long standing on a straight piece of railway track
- h3: A snowman 50 mm tall wearing a top hat, standing between two pine trees, on a 100 x 60 mm base
- h4: A desk with a chair in front of it and a table lamp on the desk, on a 100 x 80 mm base
