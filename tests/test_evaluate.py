"""Offline tests for the final evaluation."""
import json
import shutil

import pytest

import evaluate as ev
import supervisor as sup
from main import start_edit
from test_planner import plan
from test_single import END, solo, use
from test_supervisor import Team, go


@pytest.fixture
def room(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    go(Team("p4"), make(tmp_path / "runs/p4"))
    return tmp_path


def make(folder):
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def no_guard(monkeypatch):
    """Code normally corrects or refuses a wrong edit. Off, so that wrong edits reach the measuring."""
    import edits
    import measures
    monkeypatch.setattr(edits, "not_asked_for", lambda *a: [])
    monkeypatch.setattr(measures, "grow", lambda *a: None)


def edit(task, *changes):
    """The single model makes these changes to the living room."""
    out = make(ev.folder_of("single", task, 1))
    state = start_edit(ev.SOURCE, out, ev.EDITS[task], "single")
    assert state["setup"] == "single"
    _, report, llm = solo(out, *[use("change", change=[c]) for c in changes], use("build"), use("check"), use("finish"), state=state)
    assert report["status"] == "finished", report
    return ev.judge_run("single", task, 1), llm


def put(name, **values):
    return {"name": name, "set": values}


@pytest.mark.parametrize("task, changes, problem", [
    ("swap", [put("lamp", x=55, y=5), put("bookshelf", args={"height": 70})], ""),
    ("swap", [put("lamp", x=55, y=5), put("bookshelf", args={"height": 80})], "bookshelf changed by"),
    ("swap", [put("bookshelf", args={"height": 70})], "same side"),
    ("onto", [put("lamp", x=0, y=-10, rests_on="coffee_table")], ""),
    ("onto", [put("lamp", x=35, y=-10)], "does not stand on the table"),
    ("onto", [put("lamp", x=0, y=-10, rests_on="coffee_table"), put("sofa", x=1)], "sofa was changed too"),
    ("wider", [put("sofa", x=-4, args={"width": 80})], ""),
    ("wider", [put("sofa", x=-4, args={"width": 80, "depth": 32})], "sofa changed by")])
def test_edits_are_measured(room, no_guard, task, changes, problem):
    row, _ = edit(task, *changes)
    assert row["success"] == (problem == "") and problem in row["problem"]


def test_single_model_sees_the_scene_and_the_measured_change(room):
    _, llm = edit("wider", put("sofa", x=-4, args={"width": 80}))
    assert "This is a finished scene" in llm.sent[0][1]["content"] and '"coffee_table"' in llm.sent[0][1]["content"]
    assert "width 70.0 -> 80.0 mm (change +10.0)" in llm.sent[-1][-1]["content"]


def test_missing_object_is_forgotten_by_the_single_model_too(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = make(ev.folder_of("single", "missing", 1))
    state = {**sup.new_state("a rabbit, a log and three mushrooms", fault="missing"), "setup": "single"}
    _, _, llm = solo(folder, use("plan", **plan("p5")), use("build"), use("check"), use("finish"), state=state)
    assert "mushroom_2" not in json.dumps(llm.sent[-1]) and "mushroom_1" in json.dumps(llm.sent[-1])
    assert "missing" in ev.judge_run("single", "missing", 1)["problem"]
    shutil.rmtree(folder)
    make(folder)
    state = {**sup.new_state("a rabbit, a log and three mushrooms", fault="missing"), "setup": "single"}
    solo(folder, use("plan", **plan("p5")), use("build"), use("change", add=[plan("p5")["objects"][-1]]), *END, state=state)
    assert ev.judge_run("single", "missing", 1)["success"]


def test_chance():
    assert ev.chance_success(18, 18, 18, 18) == 1
    assert ev.chance_success(18, 18, 12, 18) == pytest.approx(0.0191, abs=1e-3)
    same = {k: [1, .5, 1] for k in "abcd"}
    worse = {k: [0, 0, 0] for k in "abcd"}
    assert ev.chance_looks(same, same) == 1 and ev.chance_looks(same, worse) < 0.001


def data(good, looks, cost):
    return {s: {"good": g, "n": 18, "looks": {k: [v] * 3 for k in "abcd"} if v is not None else None, "look_mean": v, "cost": c}
            for s, g, v, c in zip(("full", "novision", "single"), good, looks, cost)}


def test_the_rule():
    assert ev.decide(data((18, 17, 17), (.9, .9, .9), (.003, .002, .001)))[0] == "single"  # all alike: cheapest
    assert ev.decide(data((18, 17, 9), (.9, .9, .9), (.003, .002, .001)))[0] == "novision"  # single is out
    assert ev.decide(data((18, 17, 9), (.9, .1, .9), (.003, .002, .001)))[0] == "full"  # vision off looks worse
    assert ev.decide(data((18, 18, 9), (.1, .1, .9), (.003, .002, .001)))[0] is None
    assert ev.decide(data((18, 17, 17), (None,) * 3, (.003, .002, .001)))[0] == "single"


def test_judging_and_tables(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    blind = make(tmp_path / "blind/comparison_hard")
    setups = list(ev.SETUPS)
    key = {f"{k}-{'ABCDEFGHI'[i]}": f"{setups[i % 3]}_{k}_{i // 3 + 1}" for k in ev.QUESTIONS for i in range(9)}
    (blind / "key.json").write_text(json.dumps(key))
    replies = iter(["yyy", "y y n y y n y y n"] + ["yynyynyyn"] * 11 + ["yyyyyyyyy"] * 12)
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    ev.ask_judge("one")
    ev.ask_judge("two")
    judges = ev.read_judges()
    assert len(judges) == 2 and ev.agreement(judges) == pytest.approx(2 / 3)
    rows = [{"setup": s, "kind": "repair" if t in ev.FAULTS else "edit", "task": t, "run": n, "success": True, "problem": "",
             "cost": .001, "seconds": 9.0} for s, t, n in ev.jobs()]
    ev.write_tables(rows, judges)
    text = (tmp_path / "evaluation.md").read_text()
    assert len(rows) == 54 and "9 of 9" in text and "**Selected: Full system**" in text and "50%" in text
