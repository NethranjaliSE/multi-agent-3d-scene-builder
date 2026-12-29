"""Offline tests: the readable trace shows where a fault was made, caught and fixed."""
import show_trace


def marks(fault_log, *history):
    state = {"fault_log": fault_log, "history": [{"step": i, "agent": a, "reason": "why", "result": r} for i, (a, r) in enumerate(history, 1)]}
    return [(agent, mark) for _, agent, _, _, mark in show_trace.steps(state) if mark]


def test_fault_found_by_code():
    assert marks("lifted mug by 5 mm", ("builder", "Built mug"), ("checker", "20 of 23 checks passed. Failed: contact"),
                 ("builder", "Built mug"), ("checker", "23 of 23 checks passed."), ("vision", "No issues."), ("finish", "done")) == [
        ("the fault", "FAULT"), ("checker", "CAUGHT"), ("builder", "FIXED")]


def test_fault_found_by_reading_the_prompt_again():
    assert marks("removed mushroom_3", ("builder", "Built"), ("checker", "28 of 28 checks passed."), ("vision", "Saw. 1 issue(s): two"),
                 ("auditor", "the prompt asks for 3"), ("fixer", "Added"), ("builder", "Built"), ("checker", "35 of 35 checks passed."),
                 ("auditor", "Everything in the prompt is in the plan.")) == [
        ("the fault", "FAULT"), ("vision", "CAUGHT"), ("auditor", "CAUGHT"), ("fixer", "FIXED"), ("builder", "FIXED")]


def test_run_without_a_fault_has_no_marks():
    assert marks(None, ("builder", "Built"), ("checker", "9 of 9 checks passed.")) == []
