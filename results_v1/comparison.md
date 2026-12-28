# Comparison

Prompts 1 to 6, 3 runs each per setup. 54 of 54 runs done. Written by `compare.py`; every run is in `comparison.csv`.

| Setup | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| Full system | 18 | 18 of 18 | 100.0% | 100.0% | 0.00 | $0.0015 | 9,148 | 27 s |
| Full system, vision off | 18 | 18 of 18 | 100.0% | 100.0% | 0.00 | $0.0008 | 6,408 | 16 s |
| One model, no supervisor | 18 | 18 of 18 | 100.0% | 100.0% | 0.00 | $0.0007 | 17,894 | 10 s |

## By prompt

| Setup and prompt | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| p1, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0013 | 8,242 | 19 s |
| p1, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0009 | 6,688 | 16 s |
| p1, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0005 | 18,064 | 10 s |
| p2, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0015 | 9,807 | 27 s |
| p2, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 6,941 | 20 s |
| p2, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 18,233 | 17 s |
| p3, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0015 | 9,153 | 28 s |
| p3, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0009 | 5,902 | 16 s |
| p3, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0005 | 16,466 | 10 s |
| p4, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0016 | 10,400 | 27 s |
| p4, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0009 | 6,783 | 14 s |
| p4, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0011 | 19,269 | 11 s |
| p5, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0016 | 9,362 | 32 s |
| p5, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0008 | 6,590 | 17 s |
| p5, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0006 | 19,031 | 16 s |
| p6, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0012 | 7,922 | 20 s |
| p6, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0006 | 5,543 | 14 s |
| p6, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0005 | 16,302 | 9 s |

- **Checks passed**: the share of geometry checks passed by the delivered scene.
- **Prompt facts met**: things and sizes stated in the prompt that code finds in the scene. It stops a scene that leaves something out from scoring full marks.
- **Revision rounds**: how often the scene was changed and measured again after the first check.
- **Time**: excludes failed API calls and the waiting after them, so a bad connection does not count.
