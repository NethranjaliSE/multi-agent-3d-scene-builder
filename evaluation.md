# Evaluation: which setup is best?

**Selected: One model, no supervisor**

| Setup | Faults repaired | Edits exactly right | Looks right (yes answers) | Cost per successful run | Time (median) |
|---|---|---|---|---|---|
| Full system | 9 of 9 | 9 of 9 | 92% | $0.0017 | 31 s |
| Full system, vision off | 9 of 9 | 9 of 9 | 75% | $0.0015 | 32 s |
| One model, no supervisor | 9 of 9 | 9 of 9 | 97% | $0.0007 | 17 s |

## Why

- Repairs and edits: Full system succeeded 18 of 18 times, One model, no supervisor 18 of 18 (p = 1.000): no clear difference.
- Repairs and edits: Full system, vision off succeeded 18 of 18 times, One model, no supervisor 18 of 18 (p = 1.000): no clear difference.
- Looks: Full system got 92% yes answers, One model, no supervisor 97% (p = 0.600): no clear difference.
- Looks: Full system, vision off got 75% yes answers, One model, no supervisor 97% (p = 0.110): no clear difference.
- Cost per successful run of the setups that are left: Full system $0.0017, Full system, vision off $0.0015, One model, no supervisor $0.0007.

## The rule, fixed before the runs

A setup is out if it is clearly worse (p < 0.05) than the best one in repairs and edits together, or in looks. Of the setups that are left, the one with the lowest cost per successful run is selected.

## How to read this

- **No clear difference does not mean equally good.** It means this test is too small to tell.
- 54 of 54 runs done. 1 judge(s).
- Repairs and edits are measured by code. No model judges them.
- The missing object is also taken out of the single model's conversation, so every setup has to notice it from the prompt.
- Pictures for the looks come from `compare.py --hard`, made by the same version of the code.
- The faults and edits are the ones that showed the weak spots of version 1 (results_v1), and version 2 was improved with them in mind.

## Runs that failed

None.

Edits: swap = "Move the lamp to the other side of the sofa and make the bookshelf 10 mm taller"; onto = "Move the lamp onto the coffee table"; wider = "Make the sofa 10 mm wider". Every run is in `evaluation.csv`.
