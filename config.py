"""All model names live here, so a retired model is a one-line change.

Only Qwen models with published weights are allowed. "Plus" and "Max" models
on OpenRouter have no weights link, so do not use them.
"""
FAST = "qwen/qwen4-35b-a3b"                    # supervisor, planner
CODER = "qwen/qwen3-coder"                     # writes shape code when needed
VISION = "qwen/qwen4-35b-a3b"                  # looks at rendered images
VISION_BACKUP = "qwen/qwen3-vl-235b-a22b-instruct"  # stronger, costs more

MAX_COST_PER_RUN = 0.06  # US dollars
MAX_TOKENS_PER_RUN = 400_000
MAX_STEPS = 25           # supervisor decisions in one run
MAX_LOOKS = 4            # times the vision model may look in one run
