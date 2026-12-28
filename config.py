"""All model names and limits live here, so a retired model is a one-line change.

Only Qwen models with published weights are allowed. "Plus" and "Max" models
on OpenRouter have no weights link, so do not use them.
"""
FAST = "qwen/qwen4-35b-a3b"                    # supervisor, planner, auditor, fixer
CODER = "qwen/qwen3-coder"                     # modeller
VISION = "qwen/qwen3-vl-235b-a22b-instruct"    # looks at rendered images
VISION_BACKUP = "qwen/qwen4-35b-a3b"           # cheaper, if VISION is retired

# Who writes a custom shape, attempt by attempt. CODER got
# more shapes right first time in try_modellers.py, and mixing helps when one is stuck.
MODELLERS = [CODER, FAST, CODER, FAST]
REPAIRERS = [FAST, CODER, FAST]  # for a shape that looks wrong: FAST can see the picture, CODER cannot
SEES = {FAST, VISION}    # models that accept pictures
RIVALS = True            # two models write each new shape, and vision picks the better one
MAX_RETRIES = 2          # times the modeller may go back to one defective shape
AT_ONCE = 4              # objects modelled at the same time
MAX_REJECTED = 4         # repairs in a row that code refuses before the run gives up

MAX_COST_PER_RUN = 0.10  # US dollars, enough for scenes with ten custom objects
MAX_TOKENS_PER_RUN = 400_000
MAX_STEPS = 25           # supervisor decisions in one run
MAX_LOOKS = 4            # times the vision model may look in one run
VERSION = 2              # written into every report; runs made by an older version are made again
