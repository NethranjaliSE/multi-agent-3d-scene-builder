"""Offline tests for the web page's server. A small script plays main.py."""
import http.client
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

import app

FAKE = """
import json, pathlib, sys, time
args = sys.argv[1:]
print(json.dumps(args))
if "--resume" in args:
    out, status = args[args.index("--resume") + 1], "finished"
else:
    out, status = args[args.index("--out") + 1], "running"
prompt = args[-1]
if prompt == "break":
    pathlib.Path(out, "state.json").write_text(json.dumps({"prompt": prompt, "status": "running", "history": []}))
    sys.exit("OPENROUTER_API_KEY is missing from .env")
state = {"prompt": prompt, "status": status, "history": [{"step": 1, "agent": "checker", "reason": "r", "result": "ok"}],
         "results": [], "plan": {"notes": ["a note"]}}
pathlib.Path(out, "state.json").write_text(json.dumps(state))
if status == "running":
    time.sleep(60)
"""


@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "fake.py").write_text(FAKE)
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=secret")
    (tmp_path / "runs").mkdir()
    monkeypatch.setattr(app, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(app, "COMMAND", [sys.executable, str(tmp_path / "fake.py")])
    monkeypatch.setattr(app, "processes", {})
    monkeypatch.setattr(app, "stopped", set())
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, data=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
        if data is None:
            c.request("GET", path, headers=headers)
        else:
            c.request("POST", path, json.dumps(data), {"X-Scene-Builder": "1", **headers})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, json.loads(body) if "json" in r.headers["Content-Type"] else body
    yield call, tmp_path
    for p in app.processes.values():
        p.kill()
        p.wait()
    server.shutdown()
    server.server_close()


def wait_for(call, name, status):
    for _ in range(100):
        code, run = call(f"/api/run?name={name}")
        if run.get("status") == status and (run["history"] or status == "failed"):
            return run
        time.sleep(0.1)
    raise AssertionError(run)


def test_build_stop_and_continue(site):
    call, folder = site
    name = call("/api/start", {"prompt": "--a cat", "fault": "float"})[1]["name"]
    run = wait_for(call, name, "running")
    assert run["prompt"] == "--a cat" and run["notes"] == ["a note"]
    sent = json.loads((folder / "runs" / name / "log.txt").read_text().splitlines()[0])
    assert sent[:4] == ["--inject-fault", "float", "--setup", "full"] and sent[-2:] == ["--", "--a cat"]
    assert "being built" in call("/api/start", {"prompt": "another"})[1]["error"]
    assert call("/api/stop", {"name": name})[0] == 200
    wait_for(call, name, "paused")
    assert call("/api/resume", {"name": name})[0] == 200
    wait_for(call, name, "finished")
    assert [r["name"] for r in call("/api/runs")[1]] == [name]
    assert call("/api/resume", {"name": name})[0] == 400


def test_a_run_that_cannot_start_says_why(site):
    call, _ = site
    name = call("/api/start", {"prompt": "break"})[1]["name"]
    assert "API_KEY is missing" in wait_for(call, name, "failed")["message"]


@pytest.mark.parametrize("data", [{}, {"prompt": " "}, {"prompt": "x" * 1001}, {"prompt": "x", "fault": "rm"},
                                  {"prompt": "x", "setup": "--help"}, {"prompt": "x", "edit_of": "../.."}])
def test_bad_requests_are_refused(site, data):
    assert site[0]("/api/start", data)[0] == 400


@pytest.mark.parametrize("path", ["/file/../.env", "/file/..%2F.env", "/file/%2e%2e/.env", "/.env", "/file/a/state.json",
                                  "/file//etc/passwd", "/main.py"])
def test_private_files_cannot_be_read(site, path):
    call, folder = site
    (folder / "runs/a").mkdir()
    (folder / "runs/a/state.json").write_text("{}")
    assert call(path)[0] == 404


def test_other_websites_cannot_use_the_server(site):
    call, _ = site
    assert call("/api/runs", Host="evil.example")[0] == 403
    assert call("/api/start", {"prompt": "x"}, **{"X-Scene-Builder": "0"})[0] == 403


def test_page_and_scene_files_are_served(site):
    call, folder = site
    (folder / "runs/a/objects").mkdir(parents=True)
    (folder / "runs/a/objects/cat.stl").write_bytes(b"solid")
    assert call("/file/a/objects/cat.stl") == (200, b"solid")
    for page in ("/", "/app.js", "/viewer.js", "/style.css"):
        assert call(page)[0] == 200
