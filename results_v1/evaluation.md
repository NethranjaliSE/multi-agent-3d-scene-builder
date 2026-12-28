# Evaluation: which setup is best?

**Selected: One model, no supervisor**

| Setup | Faults repaired | Edits exactly right | Looks right (yes answers) | Cost per successful run | Time (median) |
|---|---|---|---|---|---|
| Full system | 9 of 9 | 7 of 9 | 86% | $0.0023 | 67 s |
| Full system, vision off | 9 of 9 | 7 of 9 | 78% | $0.0015 | 48 s |
| One model, no supervisor | 9 of 9 | 9 of 9 | 100% | $0.0012 | 26 s |

## Why

- Repairs and edits: Full system succeeded 16 of 18 times, One model, no supervisor 18 of 18 (p = 0.486): no clear difference.
- Repairs and edits: Full system, vision off succeeded 16 of 18 times, One model, no supervisor 18 of 18 (p = 0.486): no clear difference.
- Looks: Full system got 86% yes answers, One model, no supervisor 100% (p = 0.200): no clear difference.
- Looks: Full system, vision off got 78% yes answers, One model, no supervisor 100% (p = 0.016): clearly worse, so it is out.
- Cost per successful run of the setups that are left: Full system $0.0023, One model, no supervisor $0.0012.

## The rule, fixed before the runs

A setup is out if it is clearly worse (p < 0.05) than the best one in repairs and edits together, or in looks. Of the setups that are left, the one with the lowest cost per successful run is selected.

## How to read this

- **No clear difference does not mean equally good.** It means this test is too small to tell.
- 54 of 54 runs done. 1 judge(s).
- Repairs and edits are measured by code. No model judges them.
- The missing object is also taken out of the single model's conversation, so every setup has to notice it from the prompt.
- Pictures for the looks come from `compare.py --hard`, made before the last fixes to editing and vision.

## Runs that failed

- Full system, vision off, swap, run 1: the lamp is on the same side
- Full system, onto, run 2: floor_lamp changed by [-8.0, -8.0, -20.0] mm
- Full system, onto, run 3: floor_lamp changed by [-2.0, -2.0, -0.0] mm
- Full system, vision off, wider, run 3: sofa changed by [0.0, 10.0, 0.0] mm

Edits: swap = "Move the lamp to the other side of the sofa and make the bookshelf 10 mm taller"; onto = "Move the lamp onto the coffee table"; wider = "Make the sofa 10 mm wider". Every run is in `evaluation.csv`.
