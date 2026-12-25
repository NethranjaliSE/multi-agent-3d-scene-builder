"""Check every model in config.py. Vision models must describe a real image."""
import base64
import struct
import sys
import zlib

import requests

import config
from llm import LLM, LLMError


def red_square_png(size=64):
    """Make a plain red PNG without needing an image library."""
    def chunk(kind, data):
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)
    rows = (b"\x00" + b"\xff\x00\x00" * size) * size
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def check_open_weights(models):
    """OpenRouter lists a Hugging Face id for models with published weights."""
    try:
        data = requests.get("https://openrouter.ai/api/v1/models", timeout=60).json()["data"]
    except (requests.RequestException, ValueError, KeyError):
        print("SKIP  could not download the model list")
        return True
    listed = {m["id"]: m for m in data}
    good = True
    for model in models:
        weights = (listed.get(model) or {}).get("hugging_face_id")
        good = good and bool(weights)
        print("OK   " if weights else "FAIL ", model, "| weights:", weights or "NOT FOUND")
    return good


def main():
    image = "data:image/png;base64," + base64.b64encode(red_square_png()).decode()
    text = "Reply with the single word ready."
    see = [{"type": "text", "text": "What colour is this image? Reply with one word."},
           {"type": "image_url", "image_url": {"url": image}}]
    tests = [("fast", config.FAST, text, "ready"),
             ("coder", config.CODER, text, "ready"),
             ("vision", config.VISION, see, "red"),
             ("vision backup", config.VISION_BACKUP, see, "red")]

    ok = check_open_weights(sorted({t[1] for t in tests}))
    try:
        # high limit, because this trace keeps growing each time you run the check
        llm = LLM("runs/api_check/trace.jsonl", max_cost=1.0)
    except LLMError as exc:
        sys.exit(str(exc))
    before = llm.cost
    for role, model, content, expected in tests:
        try:
            # some models think before answering, so leave room for that
            reply = llm.chat(model, [{"role": "user", "content": content}],
                             agent="setup", reason=f"check the {role} model", max_tokens=1000)
            passed = expected in reply.lower()
            print("OK   " if passed else "FAIL ", role, "|", model, "|", reply.strip()[:60] or "(empty)")
        except LLMError as exc:
            passed = False
            print("FAIL ", role, "|", exc)
        ok = ok and passed
    print(f"Cost of this check: ${llm.cost - before:.6f}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
