# Comparison

Prompts 1 to 6, 3 runs each per setup. 54 of 54 runs done. Written by `compare.py`; every run is in `comparison.csv`.

| Setup | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| Full system | 18 | 18 of 18 | 100.0% | 100.0% | 0.00 | $0.0013 | 8,442 | 22 s |
| Full system, vision off | 18 | 18 of 18 | 100.0% | 100.0% | 0.06 | $0.0011 | 7,888 | 27 s |
| One model, no supervisor | 18 | 18 of 18 | 100.0% | 100.0% | 0.00 | $0.0007 | 19,419 | 15 s |

## By prompt

| Setup and prompt | runs | all checks and facts right | checks passed | prompt facts met | revision rounds | cost per run | tokens per run | time per run (median) |
|---|---|---|---|---|---|---|---|---|
| p1, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 7,340 | 17 s |
| p1, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0008 | 6,790 | 14 s |
| p1, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0005 | 17,979 | 9 s |
| p2, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0018 | 9,749 | 37 s |
| p2, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.33 | $0.0017 | 11,296 | 53 s |
| p2, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0008 | 19,991 | 20 s |
| p3, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0011 | 7,564 | 18 s |
| p3, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0009 | 7,586 | 22 s |
| p3, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0006 | 17,971 | 12 s |
| p4, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0017 | 10,236 | 35 s |
| p4, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 6,575 | 16 s |
| p4, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0007 | 21,512 | 16 s |
| p5, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0013 | 9,213 | 36 s |
| p5, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 8,086 | 31 s |
| p5, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 20,769 | 20 s |
| p6, Full system | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0010 | 6,550 | 14 s |
| p6, Full system, vision off | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0011 | 6,995 | 28 s |
| p6, One model, no supervisor | 3 | 3 of 3 | 100.0% | 100.0% | 0.00 | $0.0005 | 18,289 | 10 s |

- **Checks passed**: the share of geometry checks passed by the delivered scene.
- **Prompt facts met**: things and sizes stated in the prompt that code finds in the scene. It stops a scene that leaves something out from scoring full marks.
- **Revision rounds**: how often the scene was changed and measured again after the first check.
- **Time**: excludes failed API calls and the waiting after them, so a bad connection does not count.
