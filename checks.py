"""Geometry checks. Pure code: no model can change these results.

Every check returns a dict: check, target, passed, measured, limit.
All lengths are millimetres.
"""
import itertools

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh

SIZE_TOL_MM = 0.5
SIZE_TOL_ORGANIC = 0.05
MAX_GAP = 0.1
MAX_OVERLAP = 0.3
MAX_SCENE = 200.0
MIN_WALL = 1.2
EPS = 1e-3  # absorbs the rounding of 32-bit STL numbers


def result(check, target, passed, measured, limit):
    return {"check": check, "target": target, "passed": bool(passed),
            "measured": measured, "limit": limit}


# ---------- conversions ----------

def to_trimesh(solid):
    m = solid.to_mesh()
    return trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)


def to_manifold(mesh):
    return Manifold(Mesh(np.asarray(mesh.vertices, dtype=np.float32),
                         np.asarray(mesh.faces, dtype=np.uint32)))


# ---------- helpers ----------

def shells(mesh):
    """Split a mesh into its separate closed surfaces."""
    return list(mesh.split(only_watertight=False, repair=False))


def count_bodies(mesh):
    """Count solid pieces. A hollow inside a solid is a surface with negative
    volume, so it is not counted as a second piece."""
    return sum(1 for s in shells(mesh) if s.volume > 0)


def count_holes(mesh):
    """Count through-holes (the genus). A mug handle counts as one."""
    return sum(1 - s.euler_number // 2 for s in shells(mesh))


def overlap_depth(a, b):
    """Smallest tested shift that separates two solids (0 = no overlap)."""
    if (a ^ b).volume() < 1e-6:
        return 0.0
    directions = [np.array(d) / np.linalg.norm(d)
                  for d in itertools.product((-1, 0, 1), repeat=3) if any(d)]
    for depth in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.5, 1, 2, 5, 10, 20, 50):
        for d in directions:
            # EPS more than the depth, so touching faces count as separated
            if (a.translate((d * (depth + EPS)).tolist()) ^ b).volume() < 1e-6:
                return float(depth)
    return float("inf")


def thinnest_wall(mesh, samples=1500, where=False):
    """Shoot rays into the material and measure to the opposite wall.
    With where=True, also return the point where the wall is thinnest."""
    points, face_ids = trimesh.sample.sample_surface(mesh, samples, seed=0)
    points = np.vstack([points, mesh.triangles_center])
    face_ids = np.concatenate([face_ids, np.arange(len(mesh.faces))])
    dirs = -mesh.face_normals[face_ids]
    v0 = mesh.triangles[:, 0]
    e1 = mesh.triangles[:, 1] - v0
    e2 = mesh.triangles[:, 2] - v0
    thinnest, spot = np.inf, None
    for p, d in zip(points, dirs):
        h = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, h)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        s = p - v0
        u = inv * np.einsum("ij,ij->i", s, h)
        q = np.cross(s, e1)
        v = inv * (q @ d)
        t = inv * np.einsum("ij,ij->i", e2, q)
        # A wall has two sides that are parallel to within 18 degrees. Sides that meet
        # at a larger angle form a corner, which always tapers to zero.
        facing = mesh.face_normals @ d > 0.95
        hit = ok & facing & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-4)
        if hit.any() and t[hit].min() < thinnest:
            thinnest, spot = t[hit].min(), p
    return (float(thinnest), spot) if where else float(thinnest)


# ---------- the eight checks ----------

def check_closed(mesh, target):
    m = {"watertight": bool(mesh.is_watertight),
         "consistent": bool(mesh.is_winding_consistent),
         "volume": round(float(mesh.volume), 3)}
    return result("closed_mesh", target,
                  m["watertight"] and m["consistent"] and m["volume"] > 0,
                  m, "watertight, consistent, volume > 0")


def check_one_piece(mesh, target="scene"):
    n = count_bodies(mesh)
    return result("one_piece", target, n == 1, n, 1)


def check_size(mesh, target, expected, organic=False):
    """expected = [x, y, z]; use None for a size the prompt does not give."""
    measured = mesh.extents
    passed = all(
        e is None or abs(m - e) <= (e * SIZE_TOL_ORGANIC if organic else SIZE_TOL_MM) + EPS
        for m, e in zip(measured, expected))
    return result("size", target, passed, [round(float(x), 3) for x in measured],
                  {"expected": expected, "tolerance": "5%" if organic else "0.5 mm"})


def check_contact(a, b, target):
    gap = float(to_manifold(a).min_gap(to_manifold(b), 100.0))
    return result("contact", target, gap <= MAX_GAP + EPS, round(gap, 4), MAX_GAP)


def check_overlap(a, b, target):
    depth = overlap_depth(to_manifold(a), to_manifold(b))
    return result("overlap", target, depth <= MAX_OVERLAP, depth, MAX_OVERLAP)


def check_holes(mesh, target, expected):
    n = count_holes(mesh)
    return result("through_holes", target, n == expected, n, expected)


def check_hole_size(mesh, target, expected):
    """Cut the object through its middle, across each axis, and measure the openings in the cut."""
    solid, widths = to_manifold(mesh), []
    for turn in ((0, 0, 0), (90, 0, 0), (0, 90, 0)):
        s = solid.rotate(list(turn))
        b = s.bounding_box()
        for ring in s.slice((b[2] + b[5]) / 2).to_polygons():
            x, y = np.asarray(ring).T
            if np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)) < 0:  # runs the other way round: an opening
                widths.append(round(float(max(np.ptp(x), np.ptp(y))), 3))
    best = min(widths, key=lambda w: abs(w - expected), default=0.0)
    return result("through_hole_size", target, abs(best - expected) <= SIZE_TOL_MM + EPS, best, {"expected": expected, "tolerance": "0.5 mm"})


def check_steps(mesh, target, said, turn=0):
    """Measure a staircase from its mesh: every tread is a flat surface looking up.
    said may hold count, rise, run and width; what the prompt does not give is only reported."""
    mesh = mesh.copy()
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(-turn), [0, 0, 1]))
    up, levels = mesh.face_normals[:, 2] > 0.999, {}
    for area, tri in zip(mesh.area_faces[up], mesh.triangles[up]):
        levels.setdefault(round(float(tri[0][2]), 1), []).append((area, tri))
    areas = {z: sum(a for a, _ in t) for z, t in levels.items()}
    treads = sorted(z for z, a in areas.items() if a > 0.4 * max(areas.values()))
    floor = float(mesh.bounds[0][2])
    boxes = [np.concatenate([t for _, t in levels[z]]) for z in treads]
    measured = {"count": len(treads), "rise": round((treads[-1] - floor) / max(len(treads), 1), 2) if treads else 0,
                "run": round(float(np.ptp(np.concatenate(boxes)[:, 1])) / max(len(treads), 1), 2) if treads else 0,
                "width": round(float(mesh.extents[0]), 2)}
    limits = {"count": 0, "rise": SIZE_TOL_MM, "run": SIZE_TOL_MM, "width": SIZE_TOL_MM}
    passed = all(abs(measured[k] - v) <= limits[k] + EPS for k, v in said.items() if k in measured)
    return result("steps", target, passed, measured, {k: v for k, v in said.items()})


def check_fits(mesh, target="scene"):
    return result("printable_fit", target, (mesh.extents <= MAX_SCENE + EPS).all(),
                  [round(float(x), 3) for x in mesh.extents], MAX_SCENE)


def check_wall(mesh, target):
    """Run on every hard-edged object. Skip organic ones."""
    t = thinnest_wall(mesh)
    return result("printable_wall", target, t >= MIN_WALL - EPS, round(t, 3), MIN_WALL)


def check_round_trip(path):
    try:
        mesh = trimesh.load(path, force="mesh")
        closed, bodies = check_closed(mesh, path)["passed"], count_bodies(mesh)
        passed = closed and bodies == 1
        return result("round_trip", str(path), passed, f"loaded, closed: {closed}, bodies: {bodies}",
                      "closed_mesh and one_piece")
    except Exception as exc:
        return result("round_trip", str(path), False, str(exc),
                      "closed_mesh and one_piece")


def run_all(objects, scene, scene_path):
    """objects = {name: {"mesh": ..., "size": [x, y, z] or None,
                         "organic": bool, "holes": int or None,
                         "rests_on": other object's name or None,
                         "hole_mm": diameter or None, "steps": {"count", "rise", ...} or None}}"""
    out = []
    for name, o in objects.items():
        organic = o.get("organic", False)
        out.append(check_closed(o["mesh"], name))
        if o.get("size"):
            out.append(check_size(o["mesh"], name, o["size"], organic))
        if o.get("holes") is not None:
            out.append(check_holes(o["mesh"], name, o["holes"]))
        if o.get("hole_mm"):
            out.append(check_hole_size(o["mesh"], name, o["hole_mm"]))
        if o.get("steps"):
            out.append(check_steps(o["mesh"], name, o["steps"], o.get("turn", 0)))
        if not organic:
            out.append(check_wall(o["mesh"], name))
        if o.get("rests_on"):
            other = o["rests_on"]
            out.append(check_contact(o["mesh"], objects[other]["mesh"], f"{name} on {other}"))
    for a, b in itertools.combinations(objects, 2):
        out.append(check_overlap(objects[a]["mesh"], objects[b]["mesh"], f"{a} / {b}"))
    out += [check_closed(scene, "scene"), check_one_piece(scene),
            check_fits(scene), check_round_trip(scene_path)]
    return out
