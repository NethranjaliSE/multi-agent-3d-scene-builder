"""Offline tests: every library shape must be buildable, exact and printable."""
import pytest

import checks as c
import shapes as s

# name: (arguments, expected size, through-holes or None if not fixed)
CASES = {
    "block": ((20, 20, 20, 10), [20, 20, 20], 1),
    "cylinder": ((20, 10), [20, 20, 10], 0),
    "ball": ((30,), [30, 30, 30], 0),
    "closed_box": ((40, 40, 40), [40, 40, 40], 0),
    "round_table": ((60, 40), [60, 60, 40], None),
    "coffee_table": ((36, 20, 14), [36, 20, 14], None),
    "mug": ((14, 16), [None, 14, 16], 1),
    "sofa": ((60, 26, 26), [60, 26, 26], 0),
    "floor_lamp": ((18, 55), [18, 18, 55], 0),
    "bookshelf": ((30, 12, 50, 4), [30, 12, 50], 0),
    "staircase": ((10, 30, 5, 8), [30, 80, None], None),
    "gatehouse": ((100, 30, 60), [100, 30, 60], 1),
    "cat": ((26, 24, 38), [26, 24, 38], 0),
    "rabbit": ((36, 18, 34), [36, 18, 34], 0),
    "mushroom": ((12, 14), [12, 12, 14], 0),
    "custom": ((20, 10, 15), [20, 10, 15], 0),
    "hollow_log": ((50, 22), [50, None, None], 1),
}


def test_every_shape_has_a_case():
    assert set(CASES) == set(s.LIBRARY)


@pytest.mark.parametrize("name", CASES)
def test_shape(name):
    args, size, holes = CASES[name]
    mesh = c.to_trimesh(s.LIBRARY[name](*args))
    results = [c.check_closed(mesh, name), c.check_one_piece(mesh, name),
               c.check_size(mesh, name, size)]
    if holes is not None:
        results.append(c.check_holes(mesh, name, holes))
    if name not in s.ORGANIC:
        results.append(c.check_wall(mesh, name))
    assert abs(mesh.bounds[0][2]) < 1e-3  # stands on z = 0
    assert [r for r in results if not r["passed"]] == []


def test_bookshelf_can_grow_without_changing_its_footprint():
    a = c.to_trimesh(s.bookshelf(30, 12, 50)).extents
    b = c.to_trimesh(s.bookshelf(30, 12, 60)).extents
    assert abs(b[2] - a[2] - 10) < 1e-3 and abs(a[0] - b[0]) < 1e-3
