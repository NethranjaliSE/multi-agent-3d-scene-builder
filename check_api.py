"""Check the OpenRouter key and two Qwen models. Never prints the key."""
import os
import sys

import requests
from dotenv import load_dotenv

URL = "https://openrouter.ai/api/v1"
MODELS = ["qwen/qwen3-coder", "qwen/qwen3-vl-32b-instruct"]

load_dotenv()
key = os.getenv("OPENROUTER_API_KEY", "").strip()
if not key:
    sys.exit("No key found. Add OPENROUTER_API_KEY=... to the .env file.")
headers = {"Authorization": f"Bearer {key}"}

try:
    r = requests.get(f"{URL}/key", headers=headers, timeout=30)
    if r.status_code != 200:
        sys.exit(f"Key check failed: HTTP {r.status_code} {r.text[:200]}")
    info = r.json()["data"]
    print("Key works. Used: $", info.get("usage"), "| Remaining: $", info.get("limit_remaining"))

    for model in MODELS:
        r = requests.post(f"{URL}/chat/completions", headers=headers, timeout=60, json={
            "model": model, "max_tokens": 10,
            "messages": [{"role": "user", "content": "Reply with the word ready."}]})
        body = r.json()
        if r.status_code != 200 or "choices" not in body:
            print("FAIL", model, "| HTTP", r.status_code, "|", str(body.get("error"))[:200])
            continue
        usage = body.get("usage", {})
        print("OK  ", model, "|", body["choices"][0]["message"]["content"],
              "| tokens", usage.get("total_tokens"), "| cost $", usage.get("cost"))
except requests.RequestException as exc:
    sys.exit(f"Network problem: {type(exc).__name__}. Try a hotspot.")
