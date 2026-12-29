# Comparison on large scenes

Three prompts with 6 to 9 objects that need shapes written by a model, 3 runs each per setup. 27 of 27 runs done. Written by `compare.py`; every run is in `comparison_big.csv`.

| Setup | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) | blind score (1 to 5) |
|---|---|---|---|---|---|---|---|---|---|
| Full system | 9 | 9 of 9 | 100.0% | 100.0% | 0.33 | $0.0262 | 125,226 | 205 s | 4.56 |
| Full system, vision off | 9 | 9 of 9 | 100.0% | 100.0% | 0.00 | $0.0142 | 69,808 | 111 s | 4.44 |
| One model, no supervisor | 9 | 8 of 9 | 100.0% | 100.0% | 0.44 | $0.0058 | 136,238 | 132 s | 4.67 |

## By prompt

| Setup and prompt | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) | blind score (1 to 5) |
|---|---|---|---|---|---|---|---|---|---|
| b1, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0261 | 122,520 | 164 s | 4.33 |
| b1, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0187 | 84,031 | 409 s | 4.33 |
| b1, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0070 | 149,927 | 183 s | 4.00 |
| b2, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0294 | 137,167 | 208 s | 4.33 |
| b2, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0163 | 84,412 | 130 s | 5.00 |
| b2, One model, no supervisor | 3 | 2 of 3 | 100.0% | 100.0% | 1.00 | $0.0053 | 160,691 | 161 s | 5.00 |
| b3, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 1.00 | $0.0230 | 115,992 | 226 s | 5.00 |
| b3, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0076 | 40,982 | 62 s | 4.00 |
| b3, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.33 | $0.0051 | 98,096 | 84 s | 5.00 |

- **Checks passed**: the share of geometry checks passed by the delivered scene.
- **Prompt facts met**: things and sizes stated in the prompt that code finds in the scene. It stops a scene that leaves something out from scoring full marks.
- **Revision rounds**: how often the scene was changed and measured again after the first check.
- **Time**: excludes failed API calls and the waiting after them, so a bad connection does not count.
- **Blind score**: given by a person from pictures that did not say which setup made them.
- **Chance**, Full system against Full system, vision off: p = 1.000. Below 0.05 would be a clear difference in blind scores.
- **Chance**, Full system against One model, no supervisor: p = 1.000. Below 0.05 would be a clear difference in blind scores.
- **Chance**, Full system, vision off against One model, no supervisor: p = 0.550. Below 0.05 would be a clear difference in blind scores.

Prompts:

- b1: A playground on a 180 x 140 mm base: a slide, a swing, a seesaw, a climbing frame, a bench and a tree
- b2: A harbour on a 190 x 150 mm base: a lighthouse, a sailing boat, a crane, a fishing hut, an anchor and two barrels
- b3: A kitchen on a 190 x 150 mm base: a fridge, an oven, a sink, a dining table with four chairs around it, and a plant in a pot
