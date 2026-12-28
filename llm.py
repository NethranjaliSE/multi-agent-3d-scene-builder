"""OpenRouter client: retries, spending cap and a trace of every call.

The key is read from .env and is never printed or written to the trace.
"""
import json
import os
import threading
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

URL = "https://openrouter.ai/api/v1/chat/completions"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """The call failed and retrying did not help."""


class BudgetExceeded(RuntimeError):
    """The run has reached its cost limit."""


class LLM:
    def __init__(self, trace_path, max_cost=0.06, max_tokens_total=400_000,
                 retries=7, inject_api_fault=False):
        load_dotenv()
        self.key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not self.key:
            raise LLMError("OPENROUTER_API_KEY is missing from .env")
        self.trace_path = Path(trace_path)
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_cost = max_cost
        self.max_tokens_total = max_tokens_total
        self.retries = retries
        self.faults_left = 2 if inject_api_fault else 0
        self.lock = threading.Lock()  # agents may work at the same time
        self.cost, self.tokens = 0.0, 0
        for row in self._old_rows():  # a resumed run keeps its old spending
            self.cost += row.get("cost") or 0
            self.tokens += (row.get("tokens_in") or 0) + (row.get("tokens_out") or 0)

    def _old_rows(self):
        if not self.trace_path.exists():
            return
        for line in self.trace_path.read_text(encoding="utf-8").splitlines():
            try:
                yield json.loads(line)
            except ValueError:
                pass  # the process was killed while writing this line

    def seconds_lost(self):
        """Time in which nothing happened except failed calls and waiting to try again.
        With several calls at once, only moments without any good call count as lost."""
        lost, bad, good = 0.0, [], []
        for r in self._old_rows():
            length = (r.get("seconds") or 0) + (r.get("wait") or 0)
            if r.get("at") is None:  # written by an older version, one call at a time
                lost += 0 if r.get("ok") else length
            else:
                (good if r.get("ok") else bad).append((r["at"], r["at"] + length))
        edges = sorted({t for span in bad + good for t in span})
        for a, b in zip(edges, edges[1:]):
            middle = (a + b) / 2
            if any(x < middle < y for x, y in bad) and not any(x < middle < y for x, y in good):
                lost += b - a
        return lost

    def _trace(self, **row):
        with self.lock, self.trace_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _post(self, payload):
        """Return (status, body, retry_after)."""
        with self.lock:
            broken = self.faults_left > 0
            self.faults_left -= broken
        if broken:
            return 429, {"error": {"message": "injected rate limit"}}, None
        r = requests.post(URL, json=payload, timeout=(15, 240),
                          headers={"Authorization": f"Bearer {self.key}"})
        try:
            body = r.json()
        except ValueError:
            body = {"error": {"message": "reply was not JSON"}}
        return r.status_code, body, r.headers.get("Retry-After")

    def chat(self, model, messages, agent, reason, max_tokens=1500, **extra):
        """Call a model and return its text. Raises LLMError or BudgetExceeded."""
        if self.cost >= self.max_cost:
            raise BudgetExceeded(f"spent ${self.cost:.4f} of ${self.max_cost:.4f}")
        if self.tokens >= self.max_tokens_total:
            raise BudgetExceeded(f"used {self.tokens} of {self.max_tokens_total} tokens")
        payload = {"model": model, "messages": messages, "max_tokens": max_tokens, **extra}
        error = ""
        for attempt in range(1, self.retries + 1):
            start = time.time()
            retry_after, retryable = None, True
            try:
                status, body, retry_after = self._post(payload)
                if status == 200 and body.get("choices"):
                    usage = body.get("usage") or {}
                    cost = float(usage.get("cost") or 0)
                    with self.lock:
                        self.cost += cost
                        self.tokens += (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)
                    self._trace(at=round(start, 2), agent=agent, model=model, reason=reason, attempt=attempt,
                                ok=True, tokens_in=usage.get("prompt_tokens"),
                                tokens_out=usage.get("completion_tokens"), cost=cost,
                                seconds=round(time.time() - start, 2))
                    return body["choices"][0]["message"].get("content") or ""
                error = f"HTTP {status}: {str(body.get('error'))[:200]}"
                retryable = status in RETRY_STATUS or status == 200
            except (requests.ConnectionError, requests.Timeout,
                    requests.exceptions.ChunkedEncodingError) as exc:
                error = type(exc).__name__
            wait = 0
            if retryable and attempt < self.retries:
                try:
                    wait = min(float(retry_after), 60)
                except (TypeError, ValueError):
                    wait = min(2 ** attempt, 30)  # 2, 4, 8, 16, 30, 30 seconds
            self._trace(at=round(start, 2), agent=agent, model=model, reason=reason, attempt=attempt,
                        ok=False, error=error, cost=0, wait=wait,
                        seconds=round(time.time() - start, 2))
            if not retryable:
                break
            time.sleep(wait)
        raise LLMError(f"{model} failed after {attempt} attempt(s): {error}")
