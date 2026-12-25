"""Offline tests of whole runs. A scripted model plays every agent."""
import json

import pytest

import config
import supervisor as sup
from llm import BudgetExceeded, LLMError
from test_planner import PLANS, obj, plan

NEEDS = {"p2": ["table", "mug", "cat"], "p4": ["sofa", "coffee_table", "lamp", "bookshelf"],
         "p5": ["rabbit", "log", "mushroom_0", "mushroom_1", "mushroom_2"], "p7": ["box", "ball"]}


class Team:
    """Answers as each agent. The supervisor makes sensible choices from the
    status text it is shown, so the order comes from the state."""
    cost, tokens = 0.0, 0

    def __init__(self, key, fixes=(), looks=()):
        self.key, self.fixes, self.looks, self.asked = key, list(fixes), list(looks), []

    def chat(self, model, messages, agent, reason, **kw):
        self.asked.append(agent)
        content = messages[-1]["content"]
        return json.dumps(getattr(self, agent)(content if isinstance(content, str) else content[0]["text"]))

    def supervisor(self, text):
        status = text.split("State now:")[1].split("What happened")[0]
        if "plan: none" in status:
            pick = "planner"
        elif "[" in status and "waiting to be built: nothing" in status:
            pick = "fixer"
        elif "to be written: none" not in status:
            pick = "modeller"
        elif "waiting to be built: nothing" not in status:
            pick = "fixer" if "[user]" in status or "[vision]" in status or "[auditor]" in status else "builder"
        elif "checks: not run" in status:
            pick = "checker"
        elif "auditor: not done" in status:
            pick = "auditor"
        elif "vision: not done" in status:
            pick = "vision"
        else:
            pick = "finish"
        return {"agent": pick, "reason": "test"}

    def planner(self, text):
        return plan(self.key)

    def auditor(self, text):
        have = text.split("Objects: ")[1]
        return {"needed": [{"thing": n, "count": 1, "matched": [n] if f'"{n}"' in have else []}
                           for n in NEEDS.get(self.key, [])]}

    def vision(self, text):
        return {"seen": {}, "issues": self.looks.pop(0) if self.looks else []}

    def fixer(self, text):
        return self.fixes.pop(0)


def go(team, folder, **kw):
    state = sup.new_state("test prompt", **kw)
    return state, sup.run(state, team, folder, log=lambda m: None)


def built_by(state):
    return [h["result"].split(";")[0] for h in state["history"] if h["agent"] == "builder"]


@pytest.mark.parametrize("key", PLANS)
def test_full_run_finishes_with_every_check_passed(key, tmp_path):
    state, report = go(Team(key), tmp_path)
    assert report["status"] == "finished" and report["still_failing"] == []
    assert all(h["reason"] for h in state["history"])
    for name in ("scene.stl", "checks.json", "state.json", "report.json", "vision_1.png", "corner.png"):
        assert (tmp_path / name).exists()


def test_float_fault_rebuilds_only_the_mug(tmp_path):
    state, report = go(Team("p2"), tmp_path, fault="float")
    assert report["status"] == "finished" and "mug" in state["fault_log"]
    assert any("contact on mug" in h["result"] for h in state["history"])
    assert built_by(state)[1:] == ["Built mug"]


def test_tear_fault_rebuilds_only_the_torn_object(tmp_path):
    state, report = go(Team("p2"), tmp_path, fault="tear")
    torn = state["fault_log"].split()[-1]
    assert report["status"] == "finished"
    assert any("closed_mesh on " + torn in h["result"] for h in state["history"])
    assert built_by(state)[1:] == [f"Built {torn}"]


def test_missing_fault_is_noticed_and_only_the_mushroom_is_built(tmp_path):
    lost = next(o for o in plan("p5")["objects"] if o["name"] == "mushroom_2")
    state, report = go(Team("p5", fixes=[{"add": [lost], "note": "Added it back"}]), tmp_path, fault="missing")
    assert report["status"] == "finished" and "mushroom_2" in state["fault_log"]
    assert built_by(state)[1:] == ["Built mushroom_2"]


def test_vision_issue_leads_to_a_correction(tmp_path):
    issue = [{"object": "cat", "problem": "the cat is too far away", "fix": "move it closer"}]
    team = Team("p2", fixes=[{"change": [{"name": "cat", "set": {"x": 25}}]}], looks=[issue])
    state, report = go(team, tmp_path)
    assert report["status"] == "finished" and team.asked.count("vision") == 2
    assert built_by(state)[1:] == ["Built cat"]


def test_fixer_may_dismiss_vision_but_not_code_or_user(tmp_path):
    issue = [{"object": "cat", "problem": "the cat has no fur"}]
    state, report = go(Team("p2", looks=[issue], fixes=[{"dismiss": [{"problem": 1, "why": "stylised"}]}]), tmp_path)
    assert report["status"] == "finished" and state["dismissed"] == ["the cat has no fur"]


def test_edit_leaves_other_files_byte_identical(tmp_path):
    from main import start_edit
    first, second = tmp_path / "one", tmp_path / "two"
    first.mkdir(), second.mkdir()
    go(Team("p4"), first)
    state = start_edit(first, second, "move the lamp to the other side of the sofa, bookshelf 10 mm taller")
    fix = {"change": [{"name": "lamp", "set": {"x": 55, "y": 5}}, {"name": "bookshelf", "set": {"args": {"height": 70}}}]}
    report = sup.run(state, Team("p4", fixes=[fix]), second, log=lambda m: None)
    assert report["status"] == "finished"
    same = {f.stem for f in (first / "objects").glob("*.stl")
            if f.read_bytes() == (second / "objects" / f.name).read_bytes()}
    assert same == {"base", "sofa", "coffee_table"}


def test_run_resumes_after_being_killed(tmp_path):
    class Killed(Team):
        def auditor(self, text):
            raise KeyboardInterrupt
    state = sup.new_state("test prompt")
    with pytest.raises(KeyboardInterrupt):
        sup.run(state, Killed("p2"), tmp_path, log=lambda m: None)
    team = Team("p2")
    report = sup.run(sup.load_state(tmp_path), team, tmp_path, log=lambda m: None)
    assert report["status"] == "finished" and "planner" not in team.asked


def test_step_limit_returns_best_scene_and_lists_problems(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_STEPS", 9)
    issue = [{"object": "cat", "problem": "wrong"}]
    bad = {"change": [{"name": "cat", "set": {"x": 500}}]}
    state, report = go(Team("p2", looks=[issue] * 9, fixes=[bad] * 99), tmp_path)
    assert report["status"] == "stopped" and report["open_issues"]
    assert (tmp_path / "scene.stl").exists()


def test_budget_limit_still_delivers_a_scene(tmp_path):
    class Poor(Team):
        def auditor(self, text):
            raise BudgetExceeded("spent it all")
    state, report = go(Poor("p2"), tmp_path)
    assert report["status"] == "stopped" and (tmp_path / "scene.stl").exists()


def test_bad_supervisor_is_refused_then_code_steps_in(tmp_path):
    class Stubborn(Team):
        def supervisor(self, text):
            return {"agent": "finish", "reason": "I am done"}
    state, report = go(Stubborn("p1"), tmp_path)
    assert report["still_failing"] == [] and (tmp_path / "scene.stl").exists()
    assert any("REFUSED" in h["result"] for h in state["history"])
    assert any("FALLBACK" in h["reason"] for h in state["history"])


def test_dead_supervisor_does_not_stop_the_run(tmp_path):
    class Dead(Team):
        def supervisor(self, text):
            raise LLMError("offline")
    assert go(Dead("p1"), tmp_path)[1]["status"] == "finished"


def test_vision_can_be_turned_off(tmp_path):
    team = Team("p2")
    assert go(team, tmp_path, use_vision=False)[1]["status"] == "finished"
    assert "vision" not in team.asked


BOAT = """
hull_shape = hull(move(box(30, 8, 2), 0, 0, 0), move(box(40, 12, 2), 0, 0, 8))
mast = move(cylinder(2.5, 30), 0, 0, 5)
sail = move(turn(prism([[0, 0], [14, 0], [0, 22]], 2), 90, 0, 0), 0, 1, 11)
result = hull_shape + mast + sail
"""


def test_custom_shape_is_written_repaired_and_built(tmp_path):
    class Sailor(Team):
        replies = ["import os", BOAT.replace("move(cylinder(2.5, 30), 0, 0, 5)", "move(cylinder(2.5, 30), 40, 0, 5)"), BOAT]

        def chat(self, model, messages, agent, reason, **kw):
            if agent != "modeller":
                return super().chat(model, messages, agent, reason, **kw)
            self.asked.append(agent)
            return f"Here it is:\n```python\n{self.replies.pop(0)}\n```"

        def planner(self, text):
            return {"objects": [obj("boat", "custom", {"width": 40, "depth": 12, "height": 36}, on=None,
                                    describe="a sailing boat")], "notes": []}
    team = Sailor("p1")
    state, report = go(team, tmp_path)
    assert report["status"] == "finished" and report["still_failing"] == []
    assert team.asked.count("modeller") == 3
    assert (tmp_path / "jobs/boat_3/code.txt").exists()
