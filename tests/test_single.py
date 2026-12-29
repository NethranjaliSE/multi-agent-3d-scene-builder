"""Offline tests for the single-model setup and the comparison tables."""
import json
import shutil

import pytest

import compare
import config
import single
import supervisor as sup
from llm import BudgetExceeded
from test_planner import plan
from test_supervisor import BOAT, Team, go


class Solo:
    """Plays back a list of replies."""
    cost, tokens = 0.0, 0

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def seconds_lost(self):
        return 0.0

    def chat(self, model, messages, agent, reason, **kw):
        self.sent.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


def use(tool, **data):
    return {"tool": tool, "reason": "test", "input": data}


END = [use("build"), use("check"), use("look"), use("finish")]


def solo(folder, *replies, state=None):
    llm = Solo(*replies)
    state = state or {**sup.new_state("test prompt"), "setup": "single"}
    return state, single.run(state, llm, folder, log=lambda m: None), llm


def test_single_model_builds_a_scene(tmp_path):
    state, report, llm = solo(tmp_path, use("plan", **plan("p2")), *END)
    assert report["status"] == "finished" and report["still_failing"] == [] and report["revision_rounds"] == 0
    assert llm.sent[-1][-1]["content"][1]["type"] == "image_url"
    assert report["setup"] == "single"


def test_mistakes_are_explained_and_can_be_repaired(tmp_path):
    lost = plan("p5")["objects"].pop()
    short = plan("p5")
    short["objects"].pop()
    state, report, llm = solo(tmp_path, "hello", use("dance"), use("build"), use("plan", **short), use("finish"),
                              use("build"), use("check"), use("change", add=[lost]), *END)
    assert report["status"] == "finished" and report["revision_rounds"] == 1
    results = [h["result"] for h in state["history"]]
    assert "no JSON" in results[0] and "no tool 'dance'" in results[1] and "no plan" in results[2]
    assert "not built and checked" in results[4]


def test_single_model_can_write_a_shape(tmp_path):
    boat = {"objects": [{"name": "boat", "shape": "custom", "describe": "a boat", "rests_on": None,
                         "args": {"width": 40, "depth": 12, "height": 36}, "x": 0, "y": 0}]}
    state, report, _ = solo(tmp_path, use("plan", **boat), use("build"), use("shape", name="boat", code="import os"),
                            use("shape", name="boat", code=BOAT), *END)
    assert report["status"] == "finished" and "write the shape" in state["history"][1]["result"]


def test_single_run_resumes_and_stops_at_limits(tmp_path, monkeypatch):
    with pytest.raises(KeyboardInterrupt):
        solo(tmp_path, use("plan", **plan("p1")), use("build"), KeyboardInterrupt())
    _, report, _ = solo(tmp_path, use("check"), BudgetExceeded("spent"), state=sup.load_state(tmp_path))
    assert report["status"] == "stopped" and (tmp_path / "scene.stl").exists()


def test_tables_count_missing_things(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    full = compare.folder_of("full", "p5", 1)
    full.mkdir(parents=True)
    go(Team("p5"), full)
    lone = compare.folder_of("single", "p5", 1)
    lone.mkdir()
    short = plan("p5")
    short["objects"].pop()
    solo(lone, use("plan", **short), *END)
    rows = compare.read_rows()
    assert [(r["setup"], r["share_passed"], r["facts_met"]) for r in rows] == [
        ("full", 1.0, 1.0), ("single", 1.0, pytest.approx(2 / 3, abs=1e-3))]
    compare.write_tables(rows)
    text = (tmp_path / "comparison.md").read_text()
    assert "| Full system | 1 | 1 of 1 |" in text and "| One model, no supervisor | 1 | 0 of 1 |" in text


@pytest.mark.parametrize("key", compare.KEYS)
def test_prompt_facts_accept_a_right_scene(key, tmp_path):
    from planner import review
    from scene import save_scene
    p = plan(key)
    save_scene(p, review(p)[1], tmp_path)
    assert compare.facts_met(key, tmp_path) == 1


def test_blind_test_hides_the_setups_and_scores_reach_the_table(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("KEYS", "ROOT", "NAME", "TITLE", "INTRO", "SCORES"):
        monkeypatch.setattr(compare, name, getattr(compare, name))
    compare.use_hard()
    monkeypatch.setattr(compare, "KEYS", ["h4"])
    monkeypatch.setattr(compare, "REPEATS", 1)
    for setup in compare.SETUPS:
        folder = compare.folder_of(setup, "h4", 1)
        folder.mkdir(parents=True)
        solo(folder, use("plan", **plan("p1")), *END)
    compare.make_blind_test()
    sheet = (tmp_path / "blind_scores_v2.csv").read_text()
    assert "h4-C" in sheet and "single" not in sheet
    assert (compare.blind_folder() / "h4.png").exists()
    key = json.loads((compare.blind_folder() / "key.json").read_text())
    points = {"full_h4_1": 5, "novision_h4_1": 3, "single_h4_1": 2}
    lines = ["scene;score 1 to 5"] + [f"{label};{points[name]}" for label, name in key.items()]
    (tmp_path / "blind_scores_v2.csv").write_text("\n".join(lines))
    compare.write_tables(compare.read_rows())
    text = (tmp_path / "comparison_hard.md").read_text()
    assert "blind score" in text and "**Chance**, Full system against One model" in text and "| 5.00 |" in text and "| 2.00 |" in text


def test_a_repaired_shape_reaches_all_equal_objects(tmp_path):
    """Seen in a large scene: chair_1 was repaired, but chair_2 kept the broken code until the step limit."""
    boats = {"objects": [{"name": "base", "shape": "block", "args": {"width": 120, "depth": 40, "height": 3}, "x": 0, "y": 0, "rests_on": None}]
             + [{"name": f"boat_{i}", "shape": "custom", "describe": "a boat", "rests_on": "base",
                 "args": {"width": 40, "depth": 12, "height": 36}, "x": x, "y": 0} for i, x in ((1, -28), (2, 28))]}
    broken = "result = box(40, 12, 10) + move(box(2, 2, 2), 0, 0, 34)"
    state, report, _ = solo(tmp_path, use("plan", **boats), use("shape", name="boat_1", code=broken),
                            use("shape", name="boat_1", code=BOAT), *END)
    assert "problems" in state["history"][1]["result"]
    assert {o["code"].strip() for o in state["plan"]["objects"][1:]} == {BOAT.strip()} and report["status"] == "finished"


@pytest.mark.parametrize("names, right", [(["plant_in_pot"], True), (["pot", "plant"], True), ([], False)])
def test_a_plant_in_a_pot_may_be_one_thing_or_two(tmp_path, monkeypatch, names, right):
    monkeypatch.setitem(compare.FACTS, "b3", [f for f in compare.FACTS["b3"] if "plant" in f[0]])
    (tmp_path / "plan.json").write_text(json.dumps({"objects": [{"name": n, "shape": "custom"} for n in names]}))
    assert compare.facts_met("b3", tmp_path) == right
