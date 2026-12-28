"""Offline tests: what only several agents can do. Parallel work, two versions, and complaints that reach the modeller."""
import json
import threading
import time

import pytest

import agents
import config
import llm as client
import supervisor as sup
from team import together
from test_planner import base, obj, plan
from test_supervisor import BOAT, Team, go

HOUSE = "walls = box(36, 14, 20)\nresult = walls + drop(plate([[-20, 0], [20, 0], [0, 16]], 18), walls)"


def scene(*names, **extra):
    return {"objects": [base(180, 60)] + [
        obj(n, "custom", {"width": 30, "depth": 14, "height": 28}, x=-60 + 40 * i, describe=f"a {n}", **extra)
        for i, n in enumerate(names)], "notes": []}


class Crew(Team):
    """A team whose modeller answers with code. Everything sent is kept, with its model."""
    def __init__(self, things, code=lambda model, text: BOAT, **kw):
        super().__init__("p1", **kw)
        self.things, self.code, self.sent, self.busy, self.most = things, code, [], 0, 0
        self.lock, self.wait = threading.Lock(), 0

    def planner(self, text):
        return self.things

    def auditor(self, text):
        return {"needed": []}

    def chat(self, model, messages, agent, reason, **kw):
        content = messages[-1]["content"]
        text = content if isinstance(content, str) else content[0]["text"]
        with self.lock:
            self.busy += 1
            self.most = max(self.most, self.busy)
            self.sent.append((agent, model, reason, text, not isinstance(content, str)))
        time.sleep(self.wait)
        try:
            if agent == "modeller":
                return f"```python\n{self.code(model, text)}\n```"
            return super().chat(model, messages, agent, reason, **kw)
        finally:
            with self.lock:
                self.busy -= 1

    def of(self, agent):
        return [s for s in self.sent if s[0] == agent]


def test_objects_are_modelled_at_the_same_time_by_two_models(tmp_path):
    crew = Crew(scene("boat", "ship", "raft"))
    crew.wait = 0.2
    state, report = go(crew, tmp_path)
    assert report["status"] == "finished" and report["still_failing"] == []
    assert crew.most >= 4 and len(crew.of("modeller")) == 6
    assert {m for _, m, *_ in crew.of("modeller")} == set(config.MODELLERS[:2])
    assert len([s for s in crew.of("vision") if "choose the better" in s[2]]) == 3
    assert (tmp_path / "choice_boat_1.png").exists()


@pytest.mark.parametrize("answer", ["A", "B"])
def test_vision_chooses_and_its_choice_is_used(answer, tmp_path, monkeypatch):
    class Judge(Crew):
        def vision(self, text):
            return {"best": answer, "why": "clearer", "mistakes": []} if "Row 1 shows" in text else super().vision(text)
    crew = Judge(scene("boat"), lambda model, _: BOAT if model == config.CODER else HOUSE)
    state, report = go(crew, tmp_path)
    code = state["plan"]["objects"][1]["code"]
    swapped = agents.zlib.crc32(b"boat") % 2
    assert (code == BOAT.strip()) == ((answer == "A") != bool(swapped)) and report["status"] == "finished"
    assert "vision chose the version of" in next(h["result"] for h in state["history"] if h["agent"] == "modeller")


def test_without_vision_only_one_version_is_written(tmp_path):
    crew = Crew(scene("boat"))
    assert go(crew, tmp_path, use_vision=False)[1]["status"] == "finished"
    assert len(crew.of("modeller")) == 1 and crew.of("vision") == []


def test_one_model_failing_does_not_lose_the_shape(tmp_path):
    crew = Crew(scene("boat"), lambda model, _: BOAT if model == config.FAST else "import os")
    state, report = go(crew, tmp_path)
    assert report["status"] == "finished" and state["plan"]["objects"][1]["code"] == BOAT.strip()


COMPLAINT = [{"object": "boat", "problem": "the sail is upside down", "fix": "point it upwards"}]


class Repair(Crew):
    """The supervisor sends the complaint straight to the modeller, and vision likes one of the two versions."""
    better = True

    def supervisor(self, text):
        status = text.split("State now:")[1].split("What happened")[0]
        if "vision says the shape of boat looks wrong" in status:
            return {"steps": [{"agent": "modeller", "reason": "the shape itself is wrong"}]}
        return super().supervisor(text)

    def vision(self, text):
        if "Row 1 shows" in text:
            new = "One of them was made to solve this" in text
            first = agents.zlib.crc32(b"boat") % 2 == 0  # version A is the old one
            pick = ("B" if first else "A") if new and self.better else ("A" if first else "B")
            return {"best": pick, "why": "test", "mistakes": []}
        return super().vision(text)


def test_complaint_of_vision_reaches_the_modeller_with_a_picture(tmp_path):
    crew = Repair(scene("boat"), lambda model, text: HOUSE if "upside down" in text else BOAT, looks=[COMPLAINT])
    state, report = go(crew, tmp_path)
    repair = [s for s in crew.of("modeller") if "the sail is upside down" in s[3]]
    assert len(repair) == 1 and "Suggestion: point it upwards" in repair[0][3]
    assert repair[0][4] and repair[0][1] in config.SEES  # the picture went with it
    assert state["plan"]["objects"][1]["code"] == HOUSE and "fixer" not in crew.asked
    assert report["status"] == "finished" and report["open_issues"] == []
    assert [h["agent"] for h in state["history"]].count("vision") == 2


def test_a_repair_that_looks_worse_is_thrown_away(tmp_path):
    crew = Repair(scene("boat"), lambda model, text: HOUSE if "upside down" in text else BOAT, looks=[COMPLAINT])
    crew.better = False
    state, report = go(crew, tmp_path)
    assert state["plan"]["objects"][1]["code"] == BOAT.strip() and report["status"] == "finished"
    assert any("still prefers the earlier version" in h["result"] for h in state["history"])


def test_modeller_knows_what_stands_around_and_that_code_turns_it(tmp_path):
    things = {"objects": [base(100, 80), obj("desk", "coffee_table", {"width": 50, "depth": 20, "height": 25}, y=20),
                          obj("chair", "custom", {"width": 40, "depth": 14, "height": 36}, y=-15, turn=180, describe="a chair")], "notes": []}
    crew = Crew(things)
    go(crew, tmp_path)
    text = crew.of("modeller")[0][3]
    assert "In the scene it is in front of desk" in text and "Code will turn it by 180 degrees" in text
    look = next(s for s in crew.of("vision") if "choose the better" not in s[2])
    assert "chair faces away from the viewer" in look[3]


def test_both_setups_get_the_same_rules_about_direction():
    import single
    from planner import PLAN_RULES
    assert "a chair in front of" in PLAN_RULES and PLAN_RULES in single.SYSTEM
    assert "Its front faces the viewer" in agents.MODEL_PROMPT and "Its front faces the viewer" in single.SYSTEM


class Planner(Team):
    """A supervisor that chooses several steps in one answer."""
    lists = [["planner", "builder", "checker", "vision", "auditor", "finish"]]

    def supervisor(self, text):
        self.texts = getattr(self, "texts", []) + [text]
        names = self.lists[min(len(self.texts), len(self.lists)) - 1]
        return {"steps": [{"agent": n, "reason": f"because of {n}"} for n in names]}


def test_supervisor_may_choose_several_steps(tmp_path):
    crew = Planner("p2")
    crew.lists = [["planner", "builder", "checker", "vision", "auditor"], ["finish"]]
    state, report = go(crew, tmp_path)
    assert report["status"] == "finished" and crew.asked.count("supervisor") == 2
    assert [h["agent"] for h in state["history"]] == ["planner", "builder", "checker", "vision", "auditor", "finish"]
    assert all(h["reason"].startswith("because of") for h in state["history"])


def test_later_steps_are_dropped_when_something_is_wrong(tmp_path):
    crew = Planner("p2")
    crew.lists = [["planner", "builder", "checker", "vision", "auditor"], ["builder", "checker", "vision", "auditor", "finish"]]
    state, report = go(crew, tmp_path, fault="tear")
    assert report["status"] == "finished" and crew.asked.count("supervisor") == 2
    assert "damaged files: " in crew.texts[1] and "builder makes it again" in crew.texts[1]
    assert not any("REFUSED" in h["result"] or "FALLBACK" in h["reason"] for h in state["history"])


def test_supervisor_is_told_what_is_possible():
    state = sup.new_state("x")
    assert sup.possible(state) == ["planner"]
    state["plan"] = plan("p1")
    assert sup.possible(state) == ["builder", "auditor"]


def test_vision_and_auditor_work_at_the_same_time(tmp_path):
    crew = Planner("p2")
    crew.lists = [["planner", "builder", "checker", "vision", "auditor"], ["finish"]]
    meet = threading.Barrier(2, timeout=30)  # nobody passes until both are here

    def waits(answer):
        def work(text):
            meet.wait()
            return answer(text)
        return work
    crew.vision, crew.auditor = waits(crew.vision), waits(crew.auditor)
    state, report = go(crew, tmp_path)
    assert report["status"] == "finished" and not any("ERROR" in h["result"] for h in state["history"])


def test_identical_things_are_modelled_once(tmp_path):
    things = scene("boat_1", "boat_2", "boat_3")
    for o in things["objects"][1:]:
        o["describe"] = "a boat"
    things["objects"][3]["turn"] = 180
    crew = Crew(things)
    state, report = go(crew, tmp_path)
    assert report["status"] == "finished" and len(crew.of("modeller")) == 2
    assert {o["code"] for o in state["plan"]["objects"][1:]} == {BOAT.strip()}


def test_chosen_steps_survive_a_stop(tmp_path):
    class Killed(Planner):
        def vision(self, text):
            raise KeyboardInterrupt
    crew = Killed("p2")
    crew.lists = [["planner", "builder", "checker", "vision", "auditor"]]
    with pytest.raises(KeyboardInterrupt):
        sup.run(sup.new_state("test prompt"), crew, tmp_path, log=lambda m: None)
    again = Planner("p2")
    again.lists = [["vision", "auditor", "finish"]]
    report = sup.run(sup.load_state(tmp_path), again, tmp_path, log=lambda m: None)
    assert report["status"] == "finished" and "planner" not in again.asked


def test_jobs_side_by_side_keep_order_and_errors():
    out = together([lambda: 1, lambda: 1 / 0, lambda: 3])
    assert [r for r, _ in out] == [1, None, 3] and isinstance(out[1][1], ZeroDivisionError)


def test_lost_time_counts_only_moments_without_a_good_call(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    rows = [{"ok": True, "at": 0, "seconds": 10}, {"ok": False, "at": 2, "seconds": 1, "wait": 4},
            {"ok": False, "at": 20, "seconds": 1, "wait": 2}, {"ok": False, "at": 21, "seconds": 1, "wait": 4}, {"ok": False, "seconds": 5}]
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    assert client.LLM(path).seconds_lost() == pytest.approx(6 + 5)


def test_repairs_that_never_work_end_the_run_early(tmp_path):
    """Seen in a rehearsal: 20 refused repairs in a row until the step limit."""
    prompts = []

    class Stuck(Team):
        def fixer(self, text):
            prompts.append(text)
            return {"change": [{"name": "cat", "set": {"x": 500}}]}
    crew = Stuck("p2", looks=[[{"object": "cat", "problem": "wrong"}]] * 9)
    _, report = go(crew, tmp_path)
    assert report["status"] == "stopped" and "repairs could not be used" in report["stop_reason"] and report["steps"] < 12
    assert (tmp_path / "scene.stl").exists() and report["open_issues"][0]["problem"] == "wrong"
    assert any("Your last repair was refused" in t for t in prompts)
