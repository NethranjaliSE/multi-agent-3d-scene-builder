"""Offline tests: an edit changes what was asked and nothing else, in every setup."""
import json

import pytest

import edits
import supervisor as sup
from agents import apply_fix
from main import start_edit
from test_planner import plan
from test_single import END, solo, use
from test_supervisor import Team, go

ROOM = plan("p4")["objects"]


@pytest.mark.parametrize("text, wanted", [
    ("Move the lamp to the other side of the sofa and make the bookshelf 10 mm taller", {"lamp": set(), "bookshelf": {"high"}}),
    ("Move the lamp onto the coffee table", {"lamp": set()}),
    ("Make the sofa wider and deeper", {"sofa": {"wide", "deep"}}),
    ("Swap the lamp and the sofa", {"lamp": set(), "sofa": set()}),
    ("Move the shelf to the left", {"bookshelf": set()}),
    ("Move the couch to the left", None),  # code does not know a couch, so it blocks nothing
    ("Make everything cosier", None)])
def test_what_a_request_allows(text, wanted):
    assert edits.scope(text, ROOM) == wanted


def change(request, **values):
    old = plan("p4")
    return edits.not_asked_for(request, old, apply_fix(old, {"change": [{"name": n, "set": v} for n, v in values.items()]}))


def test_both_failed_edits_of_version_1_are_refused():
    """The full system made the lamp smaller when it only had to move, and vision off made the sofa deeper."""
    assert "height 60 -> 30" in change("Move the lamp onto the coffee table",
                                       lamp={"x": 0, "y": -10, "rests_on": "coffee_table", "args": {"height": 30}})[0]
    assert "depth 30 -> 40" in change("Make the sofa 10 mm wider", sofa={"args": {"width": 80, "depth": 40}})[0]


def test_right_edits_are_not_refused():
    assert change("Move the lamp onto the coffee table", lamp={"x": 0, "y": -10, "rests_on": "coffee_table"}) == []
    assert change("Make the sofa 10 mm wider", sofa={"x": -4, "args": {"width": 80}}) == []
    assert "sofa was moved" in change("Move the lamp to the left", lamp={"x": -60}, sofa={"x": 3})[0]


def room(tmp_path, request, setup="full"):
    first, second = tmp_path / "one", tmp_path / "two"
    first.mkdir(), second.mkdir()
    go(Team("p4"), first)
    return start_edit(first, second, request, setup), second


SMALL = {"change": [{"name": "lamp", "set": {"x": 0, "y": -10, "rests_on": "coffee_table", "args": {"height": 30}}}]}
RIGHT = {"change": [{"name": "lamp", "set": {"x": 0, "y": -10, "rests_on": "coffee_table"}}]}


class Mover(Team):
    def auditor(self, text):
        return {"parts": []} if "before -> now" in text else super().auditor(text)


def test_fixer_is_told_and_corrects_itself(tmp_path):
    state, folder = room(tmp_path, "Move the lamp onto the coffee table")
    team = Mover("p4", fixes=[SMALL, RIGHT])
    report = sup.run(state, team, folder, log=lambda m: None)
    lamp = next(o for o in state["plan"]["objects"] if o["name"] == "lamp")
    assert report["status"] == "finished" and lamp["args"]["height"] == 60 and lamp["rests_on"] == "coffee_table"


def test_a_change_that_is_really_needed_is_reported_and_does_not_loop(tmp_path):
    state, folder = room(tmp_path, "Move the lamp onto the coffee table")
    report = sup.run(state, Mover("p4", fixes=[SMALL] * 4), folder, log=lambda m: None)
    assert report["status"] == "finished"
    assert any(n.startswith("NOT ASKED FOR, BUT CHANGED: lamp") for n in report["changes_and_notes"])


def test_single_model_gets_the_same_rule(tmp_path):
    state, folder = room(tmp_path, "Move the lamp onto the coffee table", "single")
    _, report, llm = solo(folder, use("change", **SMALL), use("change", **RIGHT), *END, state=state)
    assert "NOT ASKED FOR" in state["history"][0]["result"] and "keeps its" in llm.sent[0][1]["content"]
    assert report["status"] == "finished"


def test_code_works_out_a_relative_size(tmp_path):
    """The fixer adds 20 instead of 10. Code knows the height before the edit."""
    state, folder = room(tmp_path, "Make the bookshelf 10 mm taller")
    wrong = {"change": [{"name": "bookshelf", "set": {"args": {"height": 80}}}]}
    sup.run(state, Mover("p4", fixes=[wrong]), folder, log=lambda m: None)
    assert next(o for o in state["plan"]["objects"] if o["name"] == "bookshelf")["args"]["height"] == 70


def test_remarks_of_vision_cannot_change_the_rest_of_an_edited_scene(tmp_path):
    remark = [{"object": "sofa", "problem": "the sofa looks plain", "fix": "add a pillow"}]
    state, folder = room(tmp_path, "Make the bookshelf 10 mm taller")
    team = Mover("p4", fixes=[{"change": [{"name": "bookshelf", "set": {"args": {"height": 70}}}]}], looks=[remark])
    report = sup.run(state, team, folder, log=lambda m: None)
    assert report["status"] == "finished" and team.asked.count("fixer") == 1


def test_a_size_from_the_first_prompt_can_be_changed_later(tmp_path):
    from planner import review
    from run_prompts import PROMPTS
    old = plan("p2")
    assert review(old, PROMPTS["p2"])[0] == []
    prompt = PROMPTS["p2"] + "\nThen the person asked for this change: Make the table 10 mm taller"
    new = json.loads(json.dumps(old))
    errors, _, _ = review(new, prompt, old)
    table = next(o for o in new["objects"] if o["name"] == "table")
    assert errors == [] and table["args"]["height"] == 50 and table["size"][2] == 50 and table["args"]["diameter"] == 60
