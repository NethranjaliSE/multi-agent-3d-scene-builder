"""Sandbox for shape code written by a model.

The code is never given to Python. A small interpreter walks through it and knows
only numbers, lists, loops, functions and the shape commands below. There is no
import, no file or network command, and no attribute access, so the code has no words
for leaving the sandbox. Three more layers protect against mistakes in this file:
  1. it runs in a separate process that is stopped after TIMEOUT seconds
  2. that process gets no environment variables, so it cannot see the API key
  3. that process refuses sockets, new processes, and files outside its job folder
"""
import ast
import json
import math
import os
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, Manifold, Mesh

TIMEOUT = 30           # seconds
MAX_CODE = 12_000      # characters
MAX_WORK = 100_000     # interpreter steps
MAX_LIST = 2_000       # items in a list
MAX_TRIANGLES = 150_000
MAX_NUMBER = 1e6

GUIDE = """Commands (millimetres and degrees; z is up; the viewer looks along +y):
box(x, y, z)                      centred in x and y, bottom at z = 0
cylinder(d, h, top=None)          upright, bottom at z = 0; top = diameter at the top (cone)
sphere(d)                         centred on the origin
ellipsoid(x, y, z)                full sizes, centred on the origin
torus(d, thick)                   flat ring centred on the origin; d = to the middle of the tube
prism(points, h)                  [[x, y], ...] outline pulled up by h
lathe(points)                     [[radius, z], ...] outline turned round the z axis
plate(points, thick)              [[x, z], ...] outline standing upright, facing the viewer,
                                  centred on y = 0; good for sails, fins, wings, walls, signs
limb(points, d)                   smooth rod through [[x, y, z], ...]
hull(a, b, ...)                   smooth skin around solids
move(s, x, y, z)  turn(s, x, y, z)  stretch(s, x, y, z)  flip_x(s)  flip_y(s)
drop(part, onto)                  moves part straight down (or up) until it lands on `onto` and
                                  sinks in 0.8 mm, so they join. Set its x and y first
stack(a, b, c, ...)               puts each solid centred on top of the one before, joined
a + b joins, a - b cuts, a & b keeps the shared part, union(list) joins a list
Also: sin cos tan (degrees) sqrt pi abs min max round int float len range sum
Python syntax: assignments, for, if, def/return, lists, list comprehensions, .append().
Not available: import, while, classes, strings, f-strings, dictionaries, any other name."""


class SandboxError(ValueError):
    """The code was refused or failed. The message is safe to show the model."""


# ---------- commands ----------

def _solid(s):
    if not isinstance(s, Manifold):
        raise SandboxError("expected a solid here")
    return s


def _outline(points):
    cs = CrossSection([[(float(x), float(y)) for x, y in points]])
    if cs.area() <= 0:  # points were listed clockwise
        cs = CrossSection([[(float(x), float(y)) for x, y in reversed(points)]])
    return cs


def _union(items):
    if not items:
        raise SandboxError("union needs at least one solid")
    out = _solid(items[0])
    for s in items[1:]:
        out = out + _solid(s)
    return out


def _limb(points, d):
    if len(points) < 2:
        raise SandboxError("limb needs at least two points")
    balls = [Manifold.sphere(d / 2, 24).translate([float(v) for v in p]) for p in points]
    return _union([Manifold.batch_hull([a, b]) for a, b in zip(balls, balls[1:])])


def _drop(part, onto):
    """Lower a part onto another until they meet, then sink it in a little."""
    a, b = _solid(part).bounding_box(), _solid(onto).bounding_box()
    if a[0] > b[3] or a[3] < b[0] or a[1] > b[4] or a[4] < b[1]:
        raise SandboxError("the part is not above the other solid; change its x or y")
    part = part.translate([0, 0, b[5] + 1 - a[2]])
    for _ in range(400):  # the gap is always a safe distance to fall
        gap = part.min_gap(onto, 1000)
        if gap < 0.005:
            return part.translate([0, 0, -0.8])
        part = part.translate([0, 0, -gap])
        if part.bounding_box()[5] < b[2]:
            break
    raise SandboxError("the part falls past the other solid; change its x or y")


def _stack(*solids):
    if len(solids) == 1 and isinstance(solids[0], list):
        solids = solids[0]
    out = _solid(solids[0])
    under = out
    for s in solids[1:]:
        a, b = _solid(s).bounding_box(), under.bounding_box()
        s = s.translate([(b[0] + b[3] - a[0] - a[3]) / 2, (b[1] + b[4] - a[1] - a[4]) / 2, 0])
        under = _drop(s, under)
        out = out + under
    return out


def _range(*a):
    if any(abs(v) > MAX_LIST for v in a):
        raise SandboxError(f"range is limited to {MAX_LIST}")
    return list(range(*(int(v) for v in a)))


COMMANDS = {
    "box": lambda x, y, z: Manifold.cube([x, y, z], True).translate([0, 0, z / 2]),
    "cylinder": lambda d, h, top=None: Manifold.cylinder(h, d / 2, (d if top is None else top) / 2, 48),
    "sphere": lambda d: Manifold.sphere(d / 2, 48),
    "ellipsoid": lambda x, y, z: Manifold.sphere(1, 48).scale([x / 2, y / 2, z / 2]),
    "torus": lambda d, thick: CrossSection.circle(thick / 2, 24).translate([d / 2, 0]).revolve(48),
    "prism": lambda points, h: _outline(points).extrude(h),
    "lathe": lambda points: _outline(points).revolve(48),
    "limb": _limb, "drop": _drop, "stack": _stack,
    "plate": lambda points, thick: _outline(points).extrude(thick).rotate([90, 0, 0]).translate([0, thick / 2, 0]),
    "hull": lambda *s: Manifold.batch_hull([_solid(i) for i in s]),
    "union": lambda *s: _union(s[0] if len(s) == 1 and isinstance(s[0], list) else list(s)),
    "move": lambda s, x=0, y=0, z=0: _solid(s).translate([x, y, z]),
    "turn": lambda s, x=0, y=0, z=0: _solid(s).rotate([x, y, z]),
    "stretch": lambda s, x=1, y=1, z=1: _solid(s).scale([x, y, z]),
    "flip_x": lambda s: _solid(s).mirror([1, 0, 0]),
    "flip_y": lambda s: _solid(s).mirror([0, 1, 0]),
    "sin": lambda a: math.sin(math.radians(a)), "cos": lambda a: math.cos(math.radians(a)),
    "tan": lambda a: math.tan(math.radians(a)), "sqrt": math.sqrt, "abs": abs,
    "min": min, "max": max, "round": round, "int": int, "float": float, "len": len,
    "range": _range, "sum": sum,
}


# ---------- interpreter ----------

class _Return(Exception):
    def __init__(self, value):
        self.value = value


class Interpreter:
    def __init__(self):
        self.work, self.depth = 0, 0
        self.functions = {}

    def run(self, code):
        if len(code) > MAX_CODE:
            raise SandboxError("the code is too long")
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
            raise SandboxError(f"syntax error: {exc}")
        names = {"pi": math.pi}
        try:
            self.block(tree.body, names)
        except _Return:
            raise SandboxError("return is only allowed inside a function")
        except RecursionError:
            raise SandboxError("the code is nested too deeply")
        result = names.get("result")
        if not isinstance(result, Manifold):
            raise SandboxError("the last solid must be stored in a variable called result")
        return result

    def tick(self, node, amount=1):
        self.work += amount
        if self.work > MAX_WORK:
            raise SandboxError("the code does too much work")

    def refuse(self, node, what):
        raise SandboxError(f"line {getattr(node, 'lineno', '?')}: {what}")

    def check(self, node, v):
        """Keep every value small and of a known kind."""
        if isinstance(v, (bool, type(None))):
            return v
        if isinstance(v, (int, float)):
            if not abs(v) <= MAX_NUMBER:
                self.refuse(node, "a number is too large")
        elif isinstance(v, list):
            if len(v) > MAX_LIST:
                self.refuse(node, "a list is too long")
        elif isinstance(v, Manifold):
            if v.num_tri() > MAX_TRIANGLES:
                self.refuse(node, "the shape has too many triangles")
        else:
            self.refuse(node, "this kind of value is not available")
        return v

    # statements
    def block(self, body, names):
        for node in body:
            self.tick(node)
            handler = getattr(self, "do_" + type(node).__name__, None)
            if handler is None:
                self.refuse(node, f"{type(node).__name__} is not available")
            handler(node, names)

    def do_Expr(self, node, names):
        if not (isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):  # docstring
            self.value(node.value, names)

    def do_Pass(self, node, names):
        pass

    def store(self, target, v, names):
        if isinstance(target, ast.Name):
            # Variables and commands live apart, so a variable called "hull" is harmless.
            names[target.id] = v
        elif isinstance(target, (ast.Tuple, ast.List)):
            if not isinstance(v, list) or len(v) != len(target.elts):
                self.refuse(target, "the number of names and values differs")
            for t, item in zip(target.elts, v):
                self.store(t, item, names)
        else:
            self.refuse(target, "only plain variable names can be assigned")

    def do_Assign(self, node, names):
        v = self.value(node.value, names)
        for target in node.targets:
            self.store(target, v, names)

    def do_AugAssign(self, node, names):
        if not isinstance(node.target, ast.Name):
            self.refuse(node, "only plain variable names can be assigned")
        old = self.see_Name(node.target, names)
        self.store(node.target, self.check(node, self.combine(node, old, self.value(node.value, names))), names)

    def do_If(self, node, names):
        self.block(node.body if self.value(node.test, names) else node.orelse, names)

    def do_For(self, node, names):
        items = self.value(node.iter, names)
        if not isinstance(items, list) or node.orelse:
            self.refuse(node, "for needs a list or range")
        for item in list(items):
            self.store(node.target, item, names)
            self.block(node.body, names)

    def do_FunctionDef(self, node, names):
        a = node.args
        if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs or node.decorator_list:
            self.refuse(node, "only simple function arguments are available")
        if node.name in COMMANDS or node.name in names:
            self.refuse(node, f"the name '{node.name}' is already taken")
        self.functions[node.name] = (node, [self.value(d, names) for d in a.defaults], names)

    def do_Return(self, node, names):
        raise _Return(None if node.value is None else self.value(node.value, names))

    # expressions
    def value(self, node, names):
        self.tick(node)
        handler = getattr(self, "see_" + type(node).__name__, None)
        if handler is None:
            self.refuse(node, f"{type(node).__name__} is not available")
        return self.check(node, handler(node, names))

    def see_Constant(self, node, names):
        return node.value

    def see_Name(self, node, names):
        if node.id not in names:
            self.refuse(node, f"'{node.id}' is not defined")
        return names[node.id]

    def see_List(self, node, names):
        return [self.value(e, names) for e in node.elts]

    see_Tuple = see_List

    def see_UnaryOp(self, node, names):
        v = self.value(node.operand, names)
        if isinstance(node.op, ast.Not):
            return not v
        if not isinstance(v, (int, float)) or isinstance(node.op, ast.Invert):
            self.refuse(node, "this sign needs a number")
        return -v if isinstance(node.op, ast.USub) else v

    def see_BinOp(self, node, names):
        return self.combine(node, self.value(node.left, names), self.value(node.right, names))

    def combine(self, node, a, b):
        op = type(node.op)
        if isinstance(a, Manifold) and isinstance(b, Manifold):
            self.tick(node, 20)
            if op is ast.Add or op is ast.BitOr:
                return a + b
            if op is ast.Sub:
                return a - b
            if op is ast.BitAnd or op is ast.BitXor:
                return a ^ b
            self.refuse(node, "solids can only use +, - and &")
        if isinstance(a, list) and isinstance(b, list) and op is ast.Add:
            return a + b
        if not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
            self.refuse(node, "these two values cannot be combined")
        try:
            if op is ast.Add:
                return a + b
            if op is ast.Sub:
                return a - b
            if op is ast.Mult:
                return a * b
            if op is ast.Div:
                return a / b
            if op is ast.FloorDiv:
                return a // b
            if op is ast.Mod:
                return a % b
            if op is ast.Pow and abs(b) <= 8:
                v = a ** b
                if isinstance(v, (int, float)):
                    return v
        except (ZeroDivisionError, OverflowError) as exc:
            self.refuse(node, str(exc))
        self.refuse(node, "this calculation is not available")

    def see_Compare(self, node, names):
        left = self.value(node.left, names)
        for op, right_node in zip(node.ops, node.comparators):
            right = self.value(right_node, names)
            if not (isinstance(left, (int, float)) and isinstance(right, (int, float))):
                self.refuse(node, "only numbers can be compared")
            ok = {ast.Lt: left < right, ast.LtE: left <= right, ast.Gt: left > right,
                  ast.GtE: left >= right, ast.Eq: left == right, ast.NotEq: left != right}.get(type(op))
            if ok is None:
                self.refuse(node, "this comparison is not available")
            if not ok:
                return False
            left = right
        return True

    def see_BoolOp(self, node, names):
        stop_on = isinstance(node.op, ast.Or)
        for v in node.values:
            if bool(self.value(v, names)) is stop_on:
                return stop_on
        return not stop_on

    def see_IfExp(self, node, names):
        return self.value(node.body if self.value(node.test, names) else node.orelse, names)

    def see_Subscript(self, node, names):
        items, i = self.value(node.value, names), self.value(node.slice, names)
        if not isinstance(items, list) or not isinstance(i, int) or not -len(items) <= i < len(items):
            self.refuse(node, "this position is not in the list")
        return items[i]

    def see_ListComp(self, node, names):
        if len(node.generators) > 2:
            self.refuse(node, "at most two loops in a list")
        out, inner = [], dict(names)

        def loop(level):
            if level == len(node.generators):
                out.append(self.value(node.elt, inner))
                self.check(node, out)
                return
            g = node.generators[level]
            items = self.value(g.iter, inner)
            if not isinstance(items, list):
                self.refuse(node, "for needs a list or range")
            for item in items:
                self.store(g.target, item, inner)
                if all(self.value(c, inner) for c in g.ifs):
                    loop(level + 1)
        loop(0)
        return out

    see_GeneratorExp = see_ListComp

    def see_Call(self, node, names):
        # the single permitted use of a dot: some_list.append(item)
        if isinstance(node.func, ast.Attribute):
            if node.func.attr != "append" or len(node.args) != 1 or node.keywords:
                self.refuse(node, f"'.{node.func.attr}' is not available")
            items = self.value(node.func.value, names)
            if not isinstance(items, list):
                self.refuse(node, "append needs a list")
            item = self.value(node.args[0], names)
            if isinstance(item, list) and self.contains(item, items):
                self.refuse(node, "a list cannot contain itself")
            items.append(item)
            self.check(node, items)
            return None
        if not isinstance(node.func, ast.Name):
            self.refuse(node, "only named commands can be called")
        args = []
        for a in node.args:
            if isinstance(a, ast.Starred):
                v = self.value(a.value, names)
                if not isinstance(v, list):
                    self.refuse(node, "* needs a list")
                args += v
            else:
                args.append(self.value(a, names))
        if any(k.arg is None for k in node.keywords):
            self.refuse(node, "** is not available")
        kwargs = {k.arg: self.value(k.value, names) for k in node.keywords}
        name = node.func.id
        self.tick(node, 10)
        if name in self.functions:
            return self.call(node, name, args, kwargs)
        if name not in COMMANDS:
            self.refuse(node, f"there is no command '{name}'")
        try:
            return COMMANDS[name](*args, **kwargs)
        except SandboxError as exc:
            self.refuse(node, f"{name}: {exc}")
        except Exception as exc:
            self.refuse(node, f"{name}: {str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__}")

    def contains(self, outer, target, depth=0):
        return outer is target or depth > 20 or any(
            isinstance(v, list) and self.contains(v, target, depth + 1) for v in outer)

    def call(self, node, name, args, kwargs):
        function, defaults, outer = self.functions[name]
        params = [a.arg for a in function.args.args]
        local = dict(outer)
        given = dict(zip(params[len(params) - len(defaults):], defaults))
        given.update(zip(params, args))
        given.update(kwargs)
        if len(args) > len(params) or set(given) != set(params):
            self.refuse(node, f"{name} needs these arguments: {', '.join(params)}")
        local.update(given)
        self.depth += 1
        if self.depth > 20:
            self.refuse(node, "functions call each other too deeply")
        try:
            self.block(function.body, local)
        except _Return as r:
            return r.value
        finally:
            self.depth -= 1
        return None


# ---------- the separate process ----------

def _lock_down(job):
    """From here on this process may only open files in its job folder."""
    job = os.path.realpath(job)

    def guard(event, args):
        if event == "open":
            path = args[0]
            if isinstance(path, int):
                return
            full = os.path.realpath(os.fsdecode(path))
            if os.path.commonpath([job, full]) != job:
                raise PermissionError("file outside the job folder")
        elif event.split(".")[0] in ("socket", "subprocess", "ctypes", "winreg", "shutil", "urllib", "ftplib",
                                     "http", "smtplib") or event.startswith(("os.", "import")):
            raise PermissionError(f"{event} is blocked")
    sys.addaudithook(guard)


def _child(job):
    code = Path(job, "code.txt").read_text(encoding="utf-8")
    code_path, mesh_path, reply_path = (os.path.join(os.path.realpath(job), n)
                                        for n in ("code.txt", "mesh.bin", "reply.json"))
    _lock_down(job)
    try:
        mesh = Interpreter().run(code).to_mesh()
        with open(mesh_path, "wb") as f:
            f.write(np.array([len(mesh.vert_properties), len(mesh.tri_verts)], dtype="<u4").tobytes())
            f.write(np.asarray(mesh.vert_properties[:, :3], dtype="<f4").tobytes())
            f.write(np.asarray(mesh.tri_verts, dtype="<u4").tobytes())
        reply = {"ok": True}
    except SandboxError as exc:
        reply = {"ok": False, "error": str(exc)}
    except Exception as exc:
        reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    with open(reply_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(reply))


def run_code(code, job):
    """Run code in the sandbox and return its solid. Raises SandboxError."""
    job = Path(job).resolve()
    job.mkdir(parents=True, exist_ok=True)
    for name in ("mesh.bin", "reply.json"):
        (job / name).unlink(missing_ok=True)
    (job / "code.txt").write_text(code, encoding="utf-8")
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "PATH", "TEMP", "TMP", "LD_LIBRARY_PATH")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    try:
        done = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), str(job)], cwd=job,
                              env=env, timeout=TIMEOUT, capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        raise SandboxError(f"the code ran longer than {TIMEOUT} seconds")
    if not (job / "reply.json").exists():
        raise SandboxError(f"the sandbox stopped without a reply (exit code {done.returncode})")
    reply = json.loads((job / "reply.json").read_text(encoding="utf-8"))
    if not reply["ok"]:
        raise SandboxError(reply["error"])
    data = (job / "mesh.bin").read_bytes()
    n_vert, n_tri = np.frombuffer(data, "<u4", 2)
    verts = np.frombuffer(data, "<f4", n_vert * 3, 8).reshape(-1, 3)
    tris = np.frombuffer(data, "<u4", n_tri * 3, 8 + n_vert * 12).reshape(-1, 3)
    solid = Manifold(Mesh(verts.copy(), tris.copy()))
    if solid.is_empty() or solid.volume() <= 0:
        raise SandboxError("the code made an empty shape")
    return solid


@lru_cache(maxsize=64)
def solid_from_code(code):
    """Same as run_code, in a temporary job folder, remembering the answer."""
    with tempfile.TemporaryDirectory() as job:
        return run_code(code, job)


if __name__ == "__main__":
    _child(sys.argv[1])
