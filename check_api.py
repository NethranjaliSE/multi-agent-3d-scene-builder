"""Check the OpenRouter key and two Qwen models. Never prints the key."""
import sys

from llm import LLM, LLMError

MODELS = ["qwen/qwen3-coder", "qwen/qwen3-vl-32b-instruct"]

failed = False
try:
    llm = LLM("runs/api_check/trace.jsonl", max_cost=0.01)
except LLMError as exc:
    sys.exit(str(exc))
for model in MODELS:
    try:
        text = llm.chat(model, [{"role": "user", "content": "Reply with the word ready."}],
                        agent="setup", reason="check that the model answers", max_tokens=10)
        print("OK  ", model, "|", text)
    except LLMError as exc:
        failed = True
        print("FAIL", exc)
print(f"Total spent by this check: ${llm.cost:.6f}")
sys.exit(1 if failed else 0)
