"""A small web page for the scene builder, on this computer only.

    python app.py

It opens http://127.0.0.1:8000 in the browser. Each scene is made by main.py in a process of
its own, exactly as on the command line. The page only starts it and shows the files it saves.
Uses nothing outside the Python standard library.
"""
import argparse
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
COMMAND = [sys.executable, str(HERE / "main.py")]
FAULTS = ("float", "tear", "missing", "api")
SETUPS = ("full", "novision", "single")
SHOWN = {".stl", ".png"}  # the only files the page may fetch from a run
MAX_PROMPT = 1000

lock = threading.Lock()
processes = {}  # run name -> process
stopped = set()  # runs that the person stopped on the page


class Problem(Exception):
    """Shown to the person on the page."""


# ---------- runs ----------

def folder_of(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(name)):
        raise Problem("There is no scene with that name.")
    return RUNS / name


def read_json(path, default=None):
    for _ in range(3):  # the run may be writing this file right now
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except (OSError, ValueError):
            time.sleep(0.05)
    return default


def is_alive(name):
    process = processes.get(name)
    return process is not None and process.poll() is None


def status_of(name, state):
    if is_alive(name):
        return "running"
    if not state:
        return "failed"
    if state["status"] != "running":
        return state["status"]
    # Stopped by the person or by a restart: can continue. Ended by itself: something is wrong.
    ended_alone = name in processes and name not in stopped and processes[name].returncode != 0
    return "failed" if ended_alone else "paused"


def list_runs():
    rows = []
    for folder in RUNS.iterdir() if RUNS.exists() else []:
        state = read_json(folder / "state.json") if folder.is_dir() else None
        if state:
            rows.append({"name": folder.name, "prompt": state.get("edit") or state["prompt"],
                         "status": status_of(folder.name, state), "time": (folder / "state.json").stat().st_mtime})
    return sorted(rows, key=lambda r: -r["time"])


def read_run(name):
    folder = folder_of(name)
    state = read_json(folder / "state.json")
    if state is None and name not in processes:
        raise Problem("There is no scene with that name.")
    trace = []
    try:
        for line in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                trace.append(json.loads(line))
            except ValueError:
                pass  # half a line: still being written
    except OSError:
        pass
    status = status_of(name, state)
    message = ""
    if status == "failed" and (folder / "log.txt").exists():
        lines = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").strip().splitlines()
        message = lines[-1] if lines else ""
    state = state or {}
    report = read_json(folder / "report.json", {}) if status in ("finished", "stopped") else {}
    checked = [h["step"] for h in state.get("history", []) if h["agent"] in ("checker", "check")]
    return {
        "name": name, "status": status, "message": message, "prompt": state.get("prompt", ""),
        "edit": state.get("edit"), "setup": state.get("setup", "full"), "fault": state.get("fault_log") or state.get("fault"),
        "stop_reason": state.get("stop_reason"),
        "history": state.get("history", []), "checks": state.get("results", []) if checked or report else [],
        "issues": state.get("issues", []) + state.get("not_rechecked", []),
        "notes": (state.get("plan") or {}).get("notes", []), "trace": trace,
        "objects": sorted(p.stem for p in (folder / "objects").glob("*.stl")) if (folder / "objects").exists() else [],
        "pictures": sorted((p.name for p in folder.glob("vision_*.png")), key=lambda n: int(re.sub(r"\D", "", n) or 0)),
        "scene": (folder / "scene.stl").exists(),
        "version": f"{status}-{checked[-1] if checked else 0}"}


def launch(name, arguments):
    folder = folder_of(name)
    folder.mkdir(parents=True, exist_ok=True)
    stopped.discard(name)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    with open(folder / "log.txt", "a", encoding="utf-8") as log:
        processes[name] = subprocess.Popen([*COMMAND, *arguments], cwd=RUNS.parent, env=env,
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    return {"name": name}


def one_at_a_time():
    if any(is_alive(n) for n in processes):
        raise Problem("A scene is being built. Wait until it is done, or stop it first.")


def start(data):
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        raise Problem("Describe the scene first.")
    if len(prompt) > MAX_PROMPT:
        raise Problem(f"Use at most {MAX_PROMPT} characters.")
    arguments = []
    if data.get("edit_of"):
        source = folder_of(data["edit_of"])
        if not (source / "state.json").exists():
            raise Problem("The scene to change is not there any more.")
        arguments += ["--edit", str(source)]
    else:
        if data.get("fault"):
            if data["fault"] not in FAULTS:
                raise Problem("There is no fault with that name.")
            arguments += ["--inject-fault", data["fault"]]
        setup = data.get("setup") or "full"
        if setup not in SETUPS:
            raise Problem("There is no setup with that name.")
        arguments += ["--setup", setup]
    with lock:
        one_at_a_time()
        name = base = f"web_{time.strftime('%Y%m%d_%H%M%S')}"
        number = 1
        while folder_of(name).exists():
            number += 1
            name = f"{base}_{number}"
        # "--" keeps a prompt that starts with a dash from being read as an option
        return launch(name, [*arguments, "--out", str(folder_of(name)), "--", prompt])


def stop(data):
    with lock:
        name = str(data.get("name"))
        if not is_alive(name):
            raise Problem("That scene is not being built.")
        stopped.add(name)
        processes[name].kill()
        processes[name].wait(10)
    return {"name": name}


def resume(data):
    with lock:
        one_at_a_time()
        name = str(data.get("name"))
        state = read_json(folder_of(name) / "state.json")
        if not state or state["status"] != "running":
            raise Problem("There is nothing to continue: that run has ended.")
        return launch(name, ["--resume", str(folder_of(name))])


# ---------- the web server ----------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Refuse other websites that try to reach this server through the browser."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host in ("127.0.0.1", "localhost"):
            return True
        self.send(403, {"error": "This page only works on this computer."})
        return False

    def answer(self, work):
        try:
            self.send(200, work())
        except Problem as exc:
            self.send(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception as exc:
            self.send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def do_GET(self):
        if not self.local():
            return
        url = urlparse(self.path)
        pages = {"/": "index.html", "/app.js": "app.js", "/viewer.js": "viewer.js", "/style.css": "style.css"}
        if url.path in pages:
            path = HERE / "ui" / pages[url.path]
            kind = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}[path.suffix]
            self.send(200, path.read_bytes(), f"{kind}; charset=utf-8")
        elif url.path == "/api/runs":
            self.answer(list_runs)
        elif url.path == "/api/run":
            self.answer(lambda: read_run(parse_qs(url.query).get("name", [""])[0]))
        elif url.path.startswith("/file/"):
            self.send_run_file(unquote(url.path[len("/file/"):]))
        else:
            self.send(404, {"error": "Not found"})

    def send_run_file(self, relative):
        root = RUNS.resolve()
        path = (root / relative).resolve()
        if root not in path.parents or path.suffix not in SHOWN or not path.is_file():
            return self.send(404, {"error": "Not found"})
        try:
            self.send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        except OSError:
            self.send(404, {"error": "Not ready yet"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(length, 20_000))
        if not self.local():
            return
        # Other websites cannot set this header without permission, so they cannot start runs.
        if self.headers.get("X-Scene-Builder") != "1":
            return self.send(403, {"error": "This request did not come from the page."})
        work = {"/api/start": start, "/api/stop": stop, "/api/resume": resume}.get(self.path)
        if work is None:
            return self.send(404, {"error": "Not found"})
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self.send(400, {"error": "The request was not valid."})
        self.answer(lambda: work(data))


def main():
    parser = argparse.ArgumentParser(description="Open the scene builder in the browser")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        sys.exit(f"Port {args.port} is in use. Try: python app.py --port {args.port + 1}")
    address = f"http://127.0.0.1:{args.port}"
    print(f"Scene builder is running at {address}\nPress Ctrl+C to stop it.")
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        for name, process in processes.items():
            if process.poll() is None:
                process.kill()
                print(f"Stopped {name}. You can continue it later from the page.")


if __name__ == "__main__":
    main()
