"""Offline tests: every number in the prompt is read, set, measured and reported by code."""
import pytest

import measures
from planner import review
from run_prompts import PROMPTS
from scene import save_scene
from test_planner import base, obj, plan


def read(text):
    return [(n["text"], n["word"], n["noun"]) for n in measures.numbers(text)]


@pytest.mark.parametrize("text, wanted", [
    (PROMPTS["p1"], [("20 mm", None, "cube"), ("10 mm", None, "hole"), ("40 x 40 mm", None, "base")]),
    (PROMPTS["p2"], [("60 mm across", "across", "table"), ("40 mm high", "high", "table"), ("120 x 80 mm", None, "base")]),
    (PROMPTS["p3"], [("30 mm wide", "wide", "step"), ("5 mm high", "high", "step"), ("8 mm deep", "deep", "step")]),
    (PROMPTS["p7"], [("50 mm", None, "ball"), ("40 mm wide", "wide", "box")]),
    ("A 60 mm wide and 40 mm high table", [("60 mm wide", "wide", "table"), ("40 mm high", "high", "table")]),
    ("A table with a height of 40 mm and a width of 60 mm", [("40 mm", "high", "table"), ("60 mm", "wide", "table")]),
    ("A 5 cm tall snowman", [("5 cm tall", "high", "snowman")]),
    ("A mug with a handle 5 mm wide", [("5 mm wide", "wide", "handle")]),
    ("Two 30 mm cubes side by side", [("30 mm", None, "cube")]),
    ("A round table with a 60 mm diameter and a 40 mm height", [("60 mm diameter", "across", "table"), ("40 mm height", "high", "table")]),
    ("A cube with 30 mm sides", [("30 mm", None, "cube")]),
    ("A snowman standing 50 mm tall", [("50 mm tall", "high", "snowman")]),
    ("A cat, 20 mm from the wall", [("20 mm", None, None)]),  # a distance, not a size
])
def test_numbers_are_read(text, wanted):
    assert read(text) == wanted


def test_centimetres_become_millimetres():
    assert measures.numbers("a 5 cm base")[0]["values"] == [50]


def test_no_number_is_guessed_when_it_could_mean_two_things():
    two = [base(80, 80), obj("mushroom_1", "mushroom", {"diameter": 10, "height": 12}, x=-20),
           obj("mushroom_2", "mushroom", {"diameter": 10, "height": 14}, x=20)]
    p = {"objects": two, "notes": []}
    review(p, "a mushroom 20 mm tall and a small mushroom on a base")
    assert [o["args"]["height"] for o in p["objects"][1:]] == [12, 14] and p["numbers"][0]["object"] is None
    review(p, "two mushrooms, each 20 mm tall, on a base")
    assert [o["args"]["height"] for o in p["objects"][1:]] == [20, 20]


def built(objects, prompt, tmp_path):
    p = {"objects": objects, "notes": []}
    errors, solids, changes = review(p, prompt)
    assert errors == []
    results = save_scene(p, solids, tmp_path)
    assert [r for r in results if not r["passed"]] == []
    return p, changes, {r["prompt_says"]: r for r in measures.proof(p["numbers"], p, results)}


@pytest.mark.parametrize("key", ["p1", "p2", "p3", "p4", "p7"])
def test_every_number_of_the_test_prompts_is_measured(key, tmp_path):
    p, changes, proof = built(plan(key)["objects"], PROMPTS[key], tmp_path)
    assert proof and all(r["measured_by_code"] == "yes" for r in proof.values())
    wrong = [k for k, r in proof.items() if not r["as_in_the_prompt"]]
    assert wrong == (["50 mm"] if key == "p7" else []) and len(changes) == len(wrong)


def test_a_size_the_planner_forgot_or_changed_is_put_right(tmp_path):
    objects = [base(120, 80), obj("table", "round_table", {"diameter": 50, "height": 30}, x=-25)]
    p, _, proof = built(objects, "A round table 60 mm across and 40 mm high on a 120 x 80 mm base", tmp_path)
    assert p["objects"][1]["size"] == [60, 60, 40] and proof["60 mm across"]["measured"] == [60, 60, 40]


def cube(name, side, **extra):
    return obj(name, "block", {"width": side, "depth": side, "height": side}, **extra)


def test_cube_larger_than_its_base_is_kept_and_reported(tmp_path):
    """The planner shrank the cube to 38 mm here, and nobody noticed."""
    p, changes, proof = built([base(40, 40), cube("cube", 38, x=1)], "A 60 mm cube on a 40 x 40 mm base", tmp_path)
    assert "CONTRADICTION" in changes[0] and "hangs about 10 mm" in changes[0]
    assert proof["60 mm"]["as_in_the_prompt"] and proof["40 x 40 mm"]["as_in_the_prompt"]


@pytest.mark.parametrize("objects, prompt, words", [
    ([base(50, 30), cube("cube_1", 20, x=-12), cube("cube_2", 20, x=12)],
     "Two 30 mm cubes side by side on a 50 x 30 mm base", "was made larger"),
    ([obj("cube", "block", {"width": 10, "depth": 10, "height": 10, "hole": 6}, on=None)],
     "A 10 mm cube with a 20 mm hole through it", "hole was reduced"),
    ([base(60, 60), obj("tower", "cylinder", {"diameter": 30, "height": 150})],
     "A tower 300 mm high on a 60 x 60 mm base", "whole scene was made smaller"),
    ([obj("plate", "block", {"width": 60, "depth": 60, "height": 3}, on=None)],
     "A 60 x 60 mm plate 0.5 mm thick", "walls must be at least"),
    ([cube("cube", 20, on=None)], "A 20 mm cube, 30 mm high", "two different sizes"),
])
def test_contradictions_are_solved_and_reported(objects, prompt, words, tmp_path):
    p, changes, proof = built(objects, prompt, tmp_path)
    assert len(changes) == 1 and words in changes[0]
    assert any(not r["as_in_the_prompt"] for r in proof.values())
    before = [dict(o["args"]) for o in p["objects"]]
    errors, _, _ = review(p, prompt)  # a later repair reviews the plan again, and nothing may drift
    assert errors == [] and [o["args"] for o in p["objects"]] == before


def test_ordinary_scene_has_no_contradiction():
    for key in ("p1", "p2", "p3", "p4", "p5", "p6"):
        assert review(plan(key), PROMPTS[key])[::2] == ([], [])


def test_steps_and_holes_are_measured_from_the_mesh(tmp_path):
    from checks import check_hole_size, check_steps, to_trimesh
    import shapes
    stairs = to_trimesh(shapes.staircase(10, 30, 5, 8, "left"))
    assert check_steps(stairs, "s", {"count": 10, "rise": 5, "run": 8, "width": 30})["passed"]
    assert not check_steps(stairs, "s", {"count": 9})["passed"] and not check_steps(stairs, "s", {"rise": 6})["passed"]
    block = to_trimesh(shapes.block(20, 20, 20, 10))
    assert check_hole_size(block, "b", 10)["passed"] and not check_hole_size(block, "b", 12)["passed"]
    assert not check_hole_size(to_trimesh(shapes.block(20, 20, 20)), "b", 10)["passed"]


def test_planner_can_report_what_no_number_shows():
    import json
    from planner import make_plan
    from test_planner import FakeLLM
    reply = {**plan("p1"), "impossible": ["The cube cannot float, so it stands on the base."]}
    p, _, _ = make_plan(FakeLLM([json.dumps(reply)]), "a floating cube", log=lambda m: None)
    assert p["notes"] == ["NOT POSSIBLE AS WRITTEN: The cube cannot float, so it stands on the base."]


def test_sizes_that_cannot_be_built_still_give_a_scene_and_a_note():
    import json
    from planner import make_plan
    from test_planner import FakeLLM
    p, solids, errors = make_plan(FakeLLM([json.dumps(plan("p6"))] * 4), "A gatehouse 60 mm wide and 50 mm deep", log=lambda m: None)
    assert solids and errors == [] and p["notes"][-1].startswith("NOT POSSIBLE AS WRITTEN")
    assert not any(r.get("as_in_the_prompt") for r in measures.proof(p["numbers"], p, []))


def test_a_broken_reader_never_stops_a_run(monkeypatch):
    monkeypatch.setattr(measures, "numbers", lambda text: 1 / 0)
    assert review(plan("p1"), PROMPTS["p1"])[0] == []


@pytest.mark.parametrize("text, side", [("a cube on a 3 mm base", "z"), ("a cube on an 80 mm base", "x")])
def test_thin_numbers_of_a_base_are_its_thickness(text, side):
    p = {"objects": [base(60, 60), cube("cube", 20)], "notes": []}
    review(p, text)
    assert side in p["objects"][0]["stated"]
