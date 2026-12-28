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

    def seconds_lost(self):
        return 0.0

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
        if "before -> now" in text:  # judge an edit from the measured numbers, as the real model should
            facts = text.split("before -> now:")[1].split("Split the request")[0]
            return {"parts": [
                {"part": "bookshelf 10 mm taller", "object": "bookshelf", "done": "(change +10.0)" in facts,
                 "measured": facts, "fix": ""},
                {"part": "lamp on the other side", "object": "lamp", "measured": facts, "fix": "",
                 "done": "left" in facts.split("sofa, now")[0].split("was")[-1] and
                         "right" in facts.split("sofa, now")[1].split("sofa")[0]}]}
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


def test_custom_shape_is_written_repaired_and_built(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RIVALS", False)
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


def test_supervisor_may_send_a_defective_shape_back(tmp_path, monkeypatch):
    """The modeller runs out of attempts, is sent back, and repairs its own code."""
    monkeypatch.setattr(config, "MODELLERS", ["m"])
    broken = BOAT.replace("move(cylinder(2.5, 30), 0, 0, 5)", "move(cylinder(2.5, 30), 40, 0, 5)")

    class Sailor(Team):
        replies, prompts = [broken, BOAT], []

        def chat(self, model, messages, agent, reason, **kw):
            if agent != "modeller":
                return super().chat(model, messages, agent, reason, **kw)
            self.asked.append(agent)
            self.prompts.append(messages[-1]["content"])
            return self.replies.pop(0)

        def supervisor(self, text):
            status = text.split("State now:")[1]
            if "modeller can repair it" in status:
                return {"agent": "modeller", "reason": "repair it"}
            return super().supervisor(text)

        def planner(self, text):
            return {"objects": [obj("boat", "custom", {"width": 40, "depth": 12, "height": 36, "describe": "a boat"},
                                    on=None)], "notes": []}
    team = Sailor("p1")
    state, report = go(team, tmp_path)
    assert report["status"] == "finished" and state["weak"] == {}
    assert "falls apart into 3 separate pieces" in team.prompts[1] and "piece 2: x" in team.prompts[1]


def test_best_scene_keeps_the_problems_vision_found(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_STEPS", 5)
    issue = [{"object": "cat", "problem": "the cat floats"}]
    state, report = go(Team("p2", looks=[issue]), tmp_path)
    assert report["status"] == "stopped" and report["open_issues"][0]["problem"] == "the cat floats"


def test_missing_fault_leaves_no_hint_for_the_agents(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_STEPS", 2)
    state, _ = go(Team("p5"), tmp_path, fault="missing")
    assert "mushroom_2" not in json.dumps([state["history"], state["plan"]])


def test_vision_cannot_reopen_a_reported_contradiction(tmp_path):
    """Seen in a real run: vision kept asking for the 50 mm ball in the 40 mm box."""
    remark = [{"object": "ball", "problem": "The ball was reduced to 36.0 mm but the person asked for 50 mm"}]
    state, report = go(Team("p7", looks=[remark]), tmp_path)
    assert report["status"] == "finished" and report["steps"] == 6
    assert any("Ignored 1 remark" in h["result"] for h in state["history"])


def test_other_problems_with_a_contradictory_object_still_count():
    from agents import about_settled_size
    settled = ["CONTRADICTION: 'ball' measures 50 but must fit inside 'box'"]
    assert not about_settled_size({"object": "ball", "problem": "the ball is not visible inside"}, settled)
    assert not about_settled_size({"object": "cat", "problem": "too small"}, settled)


def test_contradiction_is_noted_once(tmp_path):
    bigger = {"change": [{"name": "ball", "set": {"args": {"diameter": 50}, "size": [50, 50, 50]}}]}
    issue = [{"object": "ball", "problem": "the ball looks like an egg"}]
    _, report = go(Team("p7", looks=[issue], fixes=[bigger]), tmp_path)
    assert sum(n.startswith("CONTRADICTION") for n in report["changes_and_notes"]) == 1


def test_unexpected_error_in_an_agent_does_not_crash_the_run(tmp_path):
    class Odd(Exception):
        pass

    class Unlucky(Team):
        def auditor(self, text):
            if self.asked.count("auditor") == 1:
                raise Odd("from a library")
            return super().auditor(text)
    assert go(Unlucky("p1"), tmp_path)[1]["status"] == "finished"


def test_code_is_found_in_untidy_replies():
    from agents import read_code
    assert read_code("Plan:\n```\nnotes\n```\n```python\nresult = box(1, 1, 1)\n```\nDone") == "result = box(1, 1, 1)"
    assert read_code("```python\nresult = 1") == "result = 1" and read_code("") == ""


GOOD_EDIT = {"change": [{"name": "lamp", "set": {"x": 55, "y": 5}}, {"name": "bookshelf", "set": {"args": {"height": 70}}}]}


def edit_run(tmp_path, team):
    from main import start_edit
    first, second = tmp_path / "one", tmp_path / "two"
    first.mkdir(), second.mkdir()
    go(Team("p4"), first)
    state = start_edit(first, second, "move the lamp to the other side of the sofa and make the bookshelf 10 mm taller")
    return state, sup.run(state, team, second, log=lambda m: None)


def test_vision_cannot_repeat_an_edit(tmp_path):
    """Seen in a real run: the bookshelf grew by 10 mm again after every look."""
    remarks = [[{"object": "bookshelf", "problem": "bookshelf is not 10 mm taller as requested"},
                {"object": "lamp", "problem": "lamp should be on the other side of the sofa"}]] * 4
    team = Team("p4", fixes=[GOOD_EDIT], looks=remarks)
    state, report = edit_run(tmp_path, team)
    assert report["status"] == "finished" and team.asked.count("fixer") == 1
    assert next(o for o in state["plan"]["objects"] if o["name"] == "bookshelf")["args"]["height"] == 70


def test_wrong_edit_is_caught_by_the_numbers(tmp_path, monkeypatch):
    import edits
    import measures
    monkeypatch.setattr(edits, "not_asked_for", lambda *a: [])
    monkeypatch.setattr(measures, "grow", lambda *a: None)  # normally code works out the new height itself
    twice = {"change": [{"name": "lamp", "set": {"x": 55, "y": 5}}, {"name": "bookshelf", "set": {"args": {"height": 80}}}]}
    team = Team("p4", fixes=[twice, GOOD_EDIT])
    state, report = edit_run(tmp_path, team)
    assert report["status"] == "finished" and team.asked.count("fixer") == 2
    assert any("change +20.0" in h["result"] for h in state["history"])
    assert next(o for o in state["plan"]["objects"] if o["name"] == "bookshelf")["args"]["height"] == 70


def test_auditor_slip_does_not_start_a_loop(tmp_path):
    """Seen in a real run: the auditor did not match "rabbit" to the object called rabbit."""
    class Slip(Team):
        def auditor(self, text):
            return {"needed": [{"thing": "Rabbit", "count": 1, "matched": []}, {"thing": "hollow log", "count": 1, "matched": []},
                               {"thing": "mushrooms", "count": 3, "matched": ["mushroom_0"]}]}
    state, report = go(Slip("p5"), tmp_path)
    assert report["status"] == "finished" and report["steps"] == 6


def test_auditor_looks_again_when_the_fixer_disagrees(tmp_path):
    class Changes(Team):
        def auditor(self, text):
            wrong = self.asked.count("auditor") == 1
            return {"needed": [{"thing": "dragon", "count": 1, "matched": [] if wrong else ["cat"]}]}
    team = Changes("p2", fixes=[{"note": "nothing to do"}])
    state, report = go(team, tmp_path)
    assert report["status"] == "finished" and team.asked.count("fixer") == 1 and team.asked.count("auditor") == 2


def test_repairs_after_the_last_look_are_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_LOOKS", 1)
    issue = [{"object": "cat", "problem": "the cat faces the wall"}]
    _, report = go(Team("p2", looks=[issue], fixes=[{"change": [{"name": "cat", "set": {"x": 25}}]}]), tmp_path)
    assert report["repaired_but_not_seen_again"][0]["problem"] == "the cat faces the wall"


def test_positions_are_given_in_words_from_the_viewers_side():
    """Smaller y is nearer to the viewer, so it must read as "in front of"."""
    from agents import places
    from checks import to_trimesh
    from planner import review
    words = places({n: to_trimesh(s) for n, s in review(plan("p5"))[1].items()})
    assert "mushroom_0 is in front of rabbit" in words and "behind mushroom_0" in words.split("rabbit is")[1].split(";")[0]
    assert "log is" in words and "to the right of rabbit" in words and "base" not in words
    assert "mug is on top of table" in places({n: to_trimesh(s) for n, s in review(plan("p2"))[1].items()})


def moved_lamp(**change):
    from agents import apply_fix
    old = plan("p4")
    return {"original": old, "plan": apply_fix(old, {"change": [{"name": "lamp", "set": change}]})}


def test_moving_something_onto_a_table_is_visible_in_the_facts():
    """Seen in a real run: the auditor was never told that the lamp now stood on the table."""
    from agents import edit_facts
    facts = edit_facts(moved_lamp(x=0, y=-10, rests_on="coffee_table"))
    assert "NOW STANDS ON TOP OF coffee_table" in facts and "now on top of coffee_table" in facts
    assert "height of its foot above the ground 2.9 -> 16.8 mm" in facts
    assert "right of coffee_table" not in facts and "unchanged: base, sofa, coffee_table, bookshelf" in facts


def test_a_lamp_beside_the_table_is_not_called_on_it():
    from agents import edit_facts
    facts = edit_facts(moved_lamp(x=40, y=-10))
    assert "TOP OF" not in facts and "now to the right of coffee_table" in facts


def test_invented_fields_are_not_a_change():
    state = moved_lamp(z=40.5, centre_z=18)
    assert state["plan"]["objects"] == state["original"]["objects"]


def test_side_is_kept_when_something_stands_in_front():
    """In the real prompt 8 the lamp stands in front of the left end of the sofa."""
    from agents import edit_facts
    assert "now in front of and towards the left end of sofa" in edit_facts(moved_lamp(x=-28, y=5))
