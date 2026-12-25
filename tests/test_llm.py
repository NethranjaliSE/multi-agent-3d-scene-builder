"""Offline tests: the network is replaced, so no key or internet is needed."""
import json

import pytest
import requests

import llm

MSG = [{"role": "user", "content": "hi"}]


class Reply:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self.headers = {}
        self.body = body or {
            "choices": [{"message": {"content": "ready"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "cost": 0.01}}

    def json(self):
        return self.body


@pytest.fixture
def setup(monkeypatch, tmp_path):
    """Return a function that makes a client with a scripted list of replies."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-test-key")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    trace = tmp_path / "trace.jsonl"

    def make(replies, **kw):
        queue = list(replies)

        def post(*a, **k):
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        monkeypatch.setattr(llm.requests, "post", post)
        return llm.LLM(trace, **kw)
    return make, trace


def rows(trace):
    return [json.loads(line) for line in trace.read_text().splitlines()]


def ask(client):
    return client.chat("qwen/test", MSG, agent="t", reason="test")


def test_dropped_connection_is_retried(setup):
    make, trace = setup
    assert ask(make([requests.ConnectionError(), Reply()])) == "ready"
    assert [r["ok"] for r in rows(trace)] == [False, True]


def test_injected_fault_fails_twice_then_recovers(setup):
    make, trace = setup
    assert ask(make([Reply()], inject_api_fault=True)) == "ready"
    assert [r["ok"] for r in rows(trace)] == [False, False, True]


def test_bad_key_is_not_retried(setup):
    make, trace = setup
    with pytest.raises(llm.LLMError):
        ask(make([Reply(401, {"error": {"message": "bad key"}})]))
    assert len(rows(trace)) == 1


def test_gives_up_after_all_retries(setup):
    make, trace = setup
    with pytest.raises(llm.LLMError):
        ask(make([requests.Timeout()] * 3, retries=3))
    assert len(rows(trace)) == 3


def test_budget_stops_run_and_survives_restart(setup):
    make, _ = setup
    ask(make([Reply()], max_cost=0.01))
    with pytest.raises(llm.BudgetExceeded):
        ask(make([Reply()], max_cost=0.01))  # new client, same trace


def test_key_is_never_in_trace(setup):
    make, trace = setup
    ask(make([Reply()]))
    assert "secret-test-key" not in trace.read_text()
