"""Offline tests: each check must pass good geometry and catch bad geometry."""
import trimesh
from manifold3d import Manifold

import checks as c


def box(x, y, z, at=(0, 0, 0)):
    return Manifold.cube([x, y, z], True).translate(list(at))


def mesh(solid):
    return c.to_trimesh(solid)


BASE = box(40, 40, 3)  # top face is at z = 1.5


def cube_at_gap(gap):
    """A 10 mm cube above the base. A negative gap sinks it in."""
    return mesh(box(10, 10, 10, (0, 0, 1.5 + 5 + gap)))


def test_closed_mesh_catches_missing_triangles():
    good = mesh(Manifold.sphere(10, 32))
    assert c.check_closed(good, "ball")["passed"]
    torn = trimesh.Trimesh(good.vertices, good.faces[20:])
    assert not c.check_closed(torn, "ball")["passed"]


def test_one_piece():
    assert c.check_one_piece(mesh(BASE))["passed"]
    assert not c.check_one_piece(mesh(BASE + box(5, 5, 5, (0, 0, 20))))["passed"]


def test_hollow_box_is_one_piece_but_loose_ball_inside_is_not():
    hollow = box(40, 40, 40) - box(30, 30, 30)
    assert c.count_bodies(mesh(hollow)) == 1
    assert c.count_bodies(mesh(hollow + Manifold.sphere(5, 32))) == 2


def test_size():
    m = mesh(box(20, 20, 20.4))
    assert c.check_size(m, "cube", [20, 20, 20])["passed"]
    assert not c.check_size(m, "cube", [20, 20, 19])["passed"]
    assert c.check_size(m, "cat", [20, 20, 21], organic=True)["passed"]


def test_contact_catches_floating_object():
    assert c.check_contact(cube_at_gap(0.05), mesh(BASE), "cube on base")["passed"]
    assert not c.check_contact(cube_at_gap(5), mesh(BASE), "cube on base")["passed"]


def test_overlap():
    assert c.check_overlap(cube_at_gap(-0.1), mesh(BASE), "pair")["passed"]
    assert not c.check_overlap(cube_at_gap(-1), mesh(BASE), "pair")["passed"]
    assert not c.check_overlap(mesh(box(5, 5, 5)), mesh(box(20, 20, 20)), "inside")["passed"]


def test_through_holes():
    drill = Manifold.cylinder(30, 2, 2, 32, True)
    one = box(20, 20, 20) - drill
    two = one - drill.translate([6, 0, 0])
    blind = box(20, 20, 20) - drill.translate([0, 0, 10])
    assert c.count_holes(mesh(one)) == 1
    assert c.count_holes(mesh(two)) == 2
    assert c.count_holes(mesh(blind)) == 0


def test_wall_thickness():
    assert c.check_wall(mesh(box(20, 20, 1.2)), "plate")["passed"]
    assert not c.check_wall(mesh(box(20, 20, 0.8)), "plate")["passed"]
    assert not c.check_wall(mesh(box(20, 20, 20) - box(19, 19, 19)), "shell")["passed"]
    wedge = Manifold.batch_hull([box(10, 10, 0.01), box(0.01, 10, 0.01, (0, 0, 9))])
    assert c.check_wall(mesh(wedge), "a pointed roof is not a thin wall")["passed"]


def test_fits_printer():
    assert c.check_fits(mesh(box(200, 10, 10)))["passed"]
    assert not c.check_fits(mesh(box(201, 10, 10)))["passed"]


def test_round_trip(tmp_path):
    good, bad = tmp_path / "scene.stl", tmp_path / "bad.stl"
    mesh(BASE).export(good)
    bad.write_text("not an stl")
    assert c.check_round_trip(good)["passed"]
    assert not c.check_round_trip(bad)["passed"]
