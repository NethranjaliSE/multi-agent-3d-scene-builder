"""Offline tests: useful code works, and every way out is closed."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import sandbox
from sandbox import Interpreter, SandboxError, run_code

GOOD = """
def tower(h, d=8):
    return cylinder(d, h) - move(cylinder(d - 4, h), 0, 0, 2)

parts = [box(40, 20, 3)]
for i in range(4):
    x, y = 14 * cos(90 * i + 45), 7 * sin(90 * i + 45)
    parts.append(move(tower(10 + i), x, y, 2))
result = union(parts)
"""


def test_good_code_makes_a_solid(tmp_path):
    solid = run_code(GOOD, tmp_path)
    assert solid.volume() > 2400 and (tmp_path / "code.txt").exists()


def test_a_variable_may_share_its_name_with_a_command():
    assert Interpreter().run("hull = box(9, 9, 9)\nresult = hull + hull(hull, move(hull, 9, 0, 0))").volume() > 729


def test_every_command_in_the_guide_works():
    Interpreter().run("""
a = lathe([[0, 0], [5, 0], [3, 8], [0, 8]]) + torus(8, 2) + ellipsoid(4, 5, 6) + limb([[0, 0, 0], [5, 0, 9]], 2)
b = hull(sphere(3), move(sphere(2), 4, 0, 0)) + prism([[0, 0], [0, 5], [5, 0]], 3)
c = flip_x(turn(stretch(a, 1, 2, 1), 0, 0, 30)) + flip_y(b)
result = c & box(max(20, sqrt(4)), 20, sum([5, 6]) if len([1, 2]) == 2 else 1)
""")


@pytest.mark.parametrize("code", [
    "import os", "from os import system", "__import__('os')", "open('x.txt')", "eval('1')", "exec('1')",
    "result = box.__class__", "result = (1).__class__.__bases__", "x = [].append.__self__", "getattr(box, 'x')",
    "globals()", "x = 'text'", "x = f'{box}'", "x = {'a': 1}", "x = lambda: 1", "while True: pass",
    "class A: pass", "with box: pass", "try:\n  x = 1\nexcept: pass", "x = box", "print(1)",
    "global x", "del x", "assert 1", "raise 1", "def f(*a): return 1", "@box\ndef f(): return 1"])
def test_forbidden_code_is_refused(code):
    with pytest.raises(SandboxError):
        Interpreter().run(code + "\nresult = box(1, 1, 1)")


@pytest.mark.parametrize("code", [
    "x = 9 ** 9 ** 9", "x = 10 ** 8 * 10", "x = range(10 ** 6)", "x = [0]\nfor i in range(99): x = x + x",
    "def f(n): return f(n + 1)\nx = f(0)", "x = [i for i in range(2000) for j in range(2000)]",
    "for a in range(2000):\n  for b in range(2000):\n    c = 1", "x = []\nx.append(x)", "x = 1 / 0",
    "x = " + "(" * 300 + "1" + ")" * 300, "x = " + "-" * 5000 + "1"])
def test_greedy_code_is_stopped(code):
    with pytest.raises(SandboxError):
        Interpreter().run(code + "\nresult = box(1, 1, 1)")


def test_slow_code_is_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "TIMEOUT", 0.01)
    with pytest.raises(SandboxError, match="longer than"):
        run_code(GOOD, tmp_path)


def test_locked_process_cannot_reach_files_network_or_programs(tmp_path):
    """Even real Python in the locked process is blocked (second layer)."""
    job, secret = tmp_path / "job", tmp_path / "secret.txt"
    job.mkdir()
    secret.write_text("key")
    script = f"""
import sys, os, socket, subprocess
sys.path.insert(0, {str(Path(sandbox.__file__).parent)!r})
import sandbox
sandbox._lock_down({str(job)!r})
def blocked(f):
    try:
        f()
    except PermissionError:
        return True
    return False
print(blocked(lambda: open({str(secret)!r})),
      blocked(lambda: open({str(job / '..' / 'secret.txt')!r})),
      blocked(lambda: socket.create_connection(('127.0.0.1', 9), 1)),
      blocked(lambda: subprocess.run([sys.executable, '-V'])),
      blocked(lambda: os.system('echo hi')),
      not blocked(lambda: open({str(job / 'ok.txt')!r}, 'w').close()))
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert out.stdout.split() == ["True"] * 6, out.stderr


def test_sandbox_process_does_not_get_the_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret")
    seen = {}
    real = subprocess.run

    def spy(*a, **k):
        seen.update(k["env"])
        return real(*a, **k)
    monkeypatch.setattr(sandbox.subprocess, "run", spy)
    run_code("result = box(1, 2, 3)", tmp_path)
    assert "OPENROUTER_API_KEY" not in seen


def test_drop_and_stack_join_parts():
    from checks import count_bodies, to_trimesh
    solid = Interpreter().run("""
body = box(20, 20, 5) + move(cylinder(6, 10), 5, 0, 0)
ball = drop(move(sphere(8), 5, 0, 90), body)
sail = drop(move(plate([[0, 0], [8, 0], [0, 12]], 2), -8, 0, -40), body)
result = body + ball + sail + move(stack(box(9, 9, 9), cylinder(5, 5), sphere(6)), 12, 0, 0)
""")
    assert count_bodies(to_trimesh(solid)) == 1
    with pytest.raises(SandboxError, match="not above"):
        Interpreter().run("result = drop(move(box(1, 1, 1), 50, 0, 0), box(5, 5, 5))")


def test_examples_shown_to_the_modeller_are_valid():
    import agents
    examples = agents.MODEL_PROMPT.split("```python\n")[1:3]
    for code, size in zip(examples, ((32, 24, 36), (44, 18, 22))):
        code = code.split("```")[0]
        o = {"name": "x", "shape": "custom", "args": dict(zip(("width", "depth", "height"), size))}
        assert agents.shape_problems(o, code, Interpreter().run(code)) == []
