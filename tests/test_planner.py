"""Offline tests for the planner and builder. A fake model gives the replies."""
import copy
import json

import pytest

import checks
from planner import make_plan, read_json, review
from scene import save_scene


def obj(name, shape, args, on="base", x=0, y=0, **extra):
    return {"name": name, "shape": shape, "args": args, "rests_on": on, "x": x, "y": y, **extra}


def base(w, d):
    return obj("base", "block", {"width": w, "depth": d, "height": 3}, on=None, size=[w, d, None])


PLANS = {
    "p1": [base(40, 40), obj("cube", "block", {"width": 20, "depth": 20, "height": 20, "hole": 10},
                             size=[20, 20, 20], holes=1)],
    "p2": [base(120, 80), obj("table", "round_table", {"diameter": 60, "height": 40}, x=-25, size=[60, 60, 40]),
           obj("mug", "mug", {"diameter": 14, "height": 16}, on="table", x=-25),
           obj("cat", "cat", {"width": 26, "depth": 24, "height": 38}, x=32, y=-5)],
    "p3": [obj("stairs", "staircase", {"steps": 10, "width": 30, "rise": 5, "run": 8, "handrail": "left"},
               on=None, size=[30, 80, None])],
    "p4": [base(150, 120), obj("sofa", "sofa", {"width": 70, "depth": 30, "height": 30}, y=35),
           obj("coffee_table", "coffee_table", {"width": 40, "depth": 22, "height": 14}, y=-10),
           obj("lamp", "floor_lamp", {"diameter": 18, "height": 60}, x=-55, y=35),
           obj("bookshelf", "bookshelf", {"width": 34, "depth": 14, "height": 60, "shelves": 4}, x=55, y=45)],
    "p5": [base(120, 90), obj("rabbit", "rabbit", {"width": 34, "depth": 17, "height": 32}, x=-32, y=15),
           obj("log", "hollow_log", {"length": 55, "diameter": 24}, x=26, y=18, holes=1)]
          + [obj(f"mushroom_{i}", "mushroom", {"diameter": 12, "height": 14}, x=-25 + 25 * i, y=-25)
             for i in range(3)],
    "p6": [obj("gatehouse", "gatehouse", {"width": 110, "depth": 34, "height": 70}, on=None, holes=1)],
    "p7": [obj("box", "closed_box", {"width": 40, "depth": 40, "height": 40}, on=None, size=[40, 40, 40]),
           obj("ball", "ball", {"diameter": 50}, on="box", inside=True, size=[50, 50, 50])],
}


def plan(key):
    return {"objects": copy.deepcopy(PLANS[key]), "notes": []}


class FakeLLM:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def chat(self, model, messages, **kw):
        self.calls.append(messages)
        return self.replies.pop(0)


def quiet(_):
    pass


@pytest.mark.parametrize("key", PLANS)
def test_plans_for_prompts_1_to_7_pass_every_check(key, tmp_path):
    p, solids, errors = make_plan(FakeLLM([json.dumps(plan(key))]), "x", log=quiet)
    assert errors == []
    assert [r for r in save_scene(p, solids, tmp_path) if not r["passed"]] == []


def test_contradiction_is_reported_and_solved():
    p, _, errors = make_plan(FakeLLM([json.dumps(plan("p7"))]), "x", log=quiet)
    assert errors == [] and "CONTRADICTION" in p["notes"][-1]
    assert p["objects"][1]["args"]["diameter"] < 40


def test_overlap_is_sent_back_and_fixed():
    bad = plan("p4")
    bad["objects"][3]["x"] = 0  # lamp stands in the sofa
    fake = FakeLLM([json.dumps(bad), "```json\n" + json.dumps(plan("p4")) + "\n```"])
    _, _, errors = make_plan(fake, "x", log=quiet)
    assert errors == [] and len(fake.calls) == 2
    assert "touch or overlap" in fake.calls[1][-1]["content"]


@pytest.mark.parametrize("field, value, words", [
    ("shape", "dragon", "unknown shape"), ("args", {"size": 3}, "wrong args"),
    ("rests_on", "moon", "not an object"), ("x", 100, "past the edge"),
    ("size", [20, 20, 30], "measures"), ("rests_on", "cube", "circle"),
    ("name", "../evil", "unique name")])
def test_bad_plans_are_explained(field, value, words):
    p = plan("p1")
    p["objects"][1][field] = value
    assert words in " ".join(review(p)[0])


def test_best_plan_is_returned_when_attempts_run_out():
    bad = plan("p1")
    bad["objects"][1]["x"] = 15
    _, solids, errors = make_plan(FakeLLM(["no json", json.dumps(bad)]), "x", attempts=2, log=quiet)
    assert solids and len(errors) == 1


def test_same_plan_gives_identical_object_files(tmp_path):
    for folder in ("a", "b"):
        p = plan("p4")
        save_scene(p, review(p)[1], tmp_path / folder)
    for f in (tmp_path / "a/objects").glob("*.stl"):
        assert f.read_bytes() == (tmp_path / "b/objects" / f.name).read_bytes()


def test_read_json_ignores_text_around_it():
    assert read_json('Sure! {"a": 1} Done.') == {"a": 1}


def test_impossible_gatehouse_is_explained_instead_of_crashing():
    p = plan("p6")
    p["objects"][0]["args"] = {"width": 60, "depth": 30, "height": 50}
    errors, solids, _ = review(p)
    assert solids is None and "at least 78 wide" in errors[0]


@pytest.mark.parametrize("code", ["", None, "result = box(1, 1, 1)"])
def test_code_in_the_args_does_not_cost_an_attempt(code):
    """Seen in the large scenes: the planner put "code" into args and lost a whole attempt."""
    p = {"objects": [base(60, 60), obj("crane", "custom", {"width": 20, "depth": 20, "height": 40, "code": code}, describe="a crane")],
         "notes": []}
    errors, solids, _ = review(p)
    assert errors == [] and solids and "code" not in p["objects"][1]["args"]
