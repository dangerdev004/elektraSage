"""SPICE diff and the session flow behind /explain-changes. No FastAPI, no model, no network.

Fixtures (fixtures/feedback_spice.json) are real: the generators' netlists from spice_ui/tests/fixtures, and the
canvas netlists were built by the spice_ui code itself (draw the circuit, edit it, build the netlist). The model is
a fake that returns what the test tells it to."""
import json
import tempfile
from pathlib import Path

import pytest

from agent.feedback import DISCLAIMER, clear_baseline, explain, record_baseline
from agent.feedback import spice_diff as sd
from agent.feedback.explainer import HUGE_MSG, NO_BASELINE_MSG, NO_CHANGE_MSG

FIX = json.loads((Path(__file__).parent / "fixtures" / "feedback_spice.json").read_text())
RC = FIX["generated"]["rc_lowpass"]
AMP = FIX["amp"]


class FakeLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return self.reply(prompt) if callable(self.reply) else self.reply


def rc_circuit():
    return {"circuit": "rc_lowpass", "arguments": {"cutoff_hz": 1000.0}, "netlist": RC}


def labels(items):
    return [(i.label, i.kind, i.param) for i in items]


# ---------------- the diff itself ----------------
def test_identical_and_formatting_only_changes_are_not_changes():
    assert sd.diff_netlists(RC, RC) == []
    messy = "\n".join("  " + l.lower().replace(" ", "   ") for l in RC.splitlines()[1:])
    assert sd.diff_netlists(RC, "title\n" + messy) == []


def test_value_change_by_name():
    items = sd.diff_netlists(RC, RC.replace("R1 in out 1000", "R1 in out 4.7k"))
    assert labels(items) == [("R1", "changed", "resistance")]
    assert (items[0].old, items[0].new, items[0].unit) == (1000.0, 4700.0, "ohm")
    assert items[0].ratio == pytest.approx(4.7)


def test_analysis_line_change_is_reported_as_text():
    items = sd.diff_netlists(RC, RC.replace(".ac dec 20 10 100000", ".ac dec 20 10 200000"))
    assert labels(items) == [(".ac", "changed", "analysis")]
    assert "200000" in items[0].new


def test_added_removed_and_rewired():
    assert labels(sd.diff_netlists(RC, RC.replace("C1 out 0 1.591549431e-07\n", ""))) == [("C1", "removed", "capacitance")]
    assert labels(sd.diff_netlists(RC, RC.replace(".ac", "R9 out 0 10k\n.ac"))) == [("R9", "added", "resistance")]
    # C1 moved from node 'out' to node 'in': the node names are not renamed consistently, so this is a connection change
    items = sd.diff_netlists(RC, RC.replace("C1 out 0", "C1 in 0"))
    assert labels(items) == [("C1", "topology", "connection")]


def test_swapped_resistor_pins_are_the_same_circuit():
    assert sd.diff_netlists(RC, RC.replace("R1 in out 1000", "R1 out in 1000")) == []


def test_rename_of_nodes_only_is_not_a_change():
    renamed = RC.replace(" in ", " a ").replace(" out", " b")
    assert sd.diff_netlists(RC, renamed) == []


def test_subcircuit_body_is_compared_but_never_listed():
    amp = FIX["generated"]["inverting_amplifier"]
    items = sd.diff_netlists(amp, amp.replace("Rd inp inn 1e12", "Rd inp inn 1e9"))
    assert labels(items) == [("subcircuit opamp", "changed", "definition")]
    assert "1e9" not in items[0].note


def test_empty_netlists_raise():
    with pytest.raises(ValueError):
        sd.diff_netlists("title\n.end\n", RC)
    with pytest.raises(ValueError):
        sd.diff_netlists(RC, "title\n.end\n")


# ---------------- canvas netlists: why element ids matter ----------------
def test_canvas_delete_without_ids_is_noisy_and_with_ids_is_exact():
    base, cur = AMP["base"], AMP["delete"]
    noisy = sd.diff_netlists(base, cur["text"])
    exact = sd.diff_netlists(base, cur["text"], AMP["base_refs"], cur["refs"])
    assert len(noisy) > 1                      # R2 is renumbered R1, so by name it looks like several edits
    assert labels(exact) == [("R1", "removed", "resistance")]


def test_canvas_value_edit_with_ids():
    cur = AMP["value"]
    items = sd.diff_netlists(AMP["base"], cur["text"], AMP["base_refs"], cur["refs"])
    assert labels(items) == [("R1", "changed", "resistance")]
    assert items[0].new == 4700.0


def test_canvas_unedited_is_clean_with_ids():
    assert sd.diff_netlists(AMP["base"], AMP["base"], AMP["base_refs"], AMP["base_refs"]) == []


def test_new_part_with_a_colliding_name_gets_its_own_label():
    base_refs = {"1": "V1", "6": "R1", "9": "B1", "11": "R2"}
    cur = AMP["base"].replace(".tran", "R3 out 0 1k\n.tran")
    refs = dict(base_refs, **{"40": "R3"})
    assert labels(sd.diff_netlists(AMP["base"], cur, base_refs, refs)) == [("R3", "added", "resistance")]


# ---------------- generator vs canvas text (names differ): value mode ----------------
def test_value_mode_is_chosen_and_flagged_when_names_differ():
    canvas = FIX["canvas_rc"]                   # V1/R1/C1 against Vin/R1/C1: most names differ or the text differs
    mode = sd.match_mode(FIX["generated"]["butterworth_lowpass_2nd"], canvas)
    assert mode == "value"


# ---------------- the session flow ----------------
@pytest.fixture
def out():
    with tempfile.TemporaryDirectory() as d:
        yield d


def run(out, netlist, llm, sid="s1", **kw):
    return explain(out, "spice", sid, netlist, {}, llm, **kw)


def test_no_baseline(out):
    llm = FakeLLM("never called")
    res = run(out, RC, llm)
    assert (res["source"], res["text"], llm.prompts) == ("no_baseline", NO_BASELINE_MSG, [])


def test_no_change_does_not_call_the_model(out):
    assert record_baseline(out, "spice", "s1", rc_circuit())
    llm = FakeLLM("never called")
    res = run(out, RC, llm)
    assert (res["source"], res["text"], llm.prompts) == ("no_change", NO_CHANGE_MSG, [])


def test_llm_explanation_uses_diff_spec_and_disclaimer(out):
    record_baseline(out, "spice", "s1", rc_circuit())
    llm = FakeLLM("R1 went from 1k to 4.7k ohm. The cutoff is likely lower.")
    res = run(out, RC.replace("R1 in out 1000", "R1 in out 4.7k"), llm)
    assert res["source"] == "llm" and res["n_changes"] == 1
    assert res["text"].endswith(DISCLAIMER)
    prompt = llm.prompts[0]
    assert "cutoff_hz" in prompt and "R1" in prompt and "4.7k" in prompt


def test_invented_number_falls_back_to_code_written_list(out):
    record_baseline(out, "spice", "s1", rc_circuit())
    llm = FakeLLM("R1 changed from 1k to 4.7k, so the cutoff moves to about 340 Hz.")
    res = run(out, RC.replace("R1 in out 1000", "R1 in out 4.7k"), llm)
    assert res["source"] == "fallback" and "340" not in res["text"] and "R1" in res["text"]
    assert res["text"].endswith(DISCLAIMER) and len(llm.prompts) == 2       # one retry, then the fallback


def test_a_different_circuit_is_not_itemised(out):
    record_baseline(out, "spice", "s1", rc_circuit())
    llm = FakeLLM("never called")
    res = run(out, FIX["generated"]["butterworth_lowpass_2nd"], llm)
    assert res["source"] == "huge_diff" and res["text"] == HUGE_MSG and llm.prompts == []


def test_canvas_path_end_to_end(out):
    record_baseline(out, "spice", "s1", {"circuit": "inverting_amplifier", "arguments": {"gain": 3.0},
                                          "netlist": FIX["generated"]["inverting_amplifier"]})
    cur = AMP["value"]
    llm = FakeLLM("R1 changed from 1k to 4.7k ohm.")
    res = run(out, cur["text"], llm, refs=cur["refs"], baseline_netlist=AMP["base"], baseline_refs=AMP["base_refs"])
    assert res["source"] == "llm" and res["n_changes"] == 1
    assert "compared by value only" not in res["text"]


def test_value_mode_caveat_is_added_by_code(out):
    record_baseline(out, "spice", "s1", {"circuit": "inverting_amplifier", "arguments": {"gain": 3.0},
                                          "netlist": FIX["generated"]["inverting_amplifier"]})
    cur = AMP["value"]["text"]                   # canvas text with no id maps: parts are matched by value
    res = run(out, cur, FakeLLM("One resistor changed from 1k to 4.7k ohm."))
    assert res["source"] == "llm" and "compared by value only" in res["text"]
    assert res["text"].endswith(DISCLAIMER)


def test_compare_errors_are_messages_not_exceptions(out):
    record_baseline(out, "spice", "s1", rc_circuit())
    res = run(out, "title\n.end\n", FakeLLM("x"))
    assert res["source"] == "compare_error" and "no circuit parts" in res["text"]
    assert run(out, "   ", FakeLLM("x"))["source"] == "compare_error"


def test_llm_exception_gives_the_plain_list(out):
    record_baseline(out, "spice", "s1", rc_circuit())

    def boom(prompt):
        raise RuntimeError("model down")
    res = run(out, RC.replace("R1 in out 1000", "R1 in out 4.7k"), boom)
    assert res["source"] == "llm_error" and "R1" in res["text"] and res["text"].endswith(DISCLAIMER)


def test_new_generation_replaces_the_baseline_and_clear_removes_it(out):
    record_baseline(out, "spice", "s1", rc_circuit())
    record_baseline(out, "spice", "s1", {"circuit": "x", "arguments": {}, "netlist": FIX["generated"]["butterworth_lowpass_2nd"]})
    assert run(out, FIX["generated"]["butterworth_lowpass_2nd"], FakeLLM("x"))["source"] == "no_change"
    clear_baseline(out, "spice", "s1")
    assert run(out, RC, FakeLLM("x"))["source"] == "no_baseline"


def test_sessions_and_targets_do_not_share_baselines(out):
    record_baseline(out, "spice", "s1", rc_circuit())
    assert run(out, RC, FakeLLM("x"), sid="s2")["source"] == "no_baseline"
    assert explain(out, "circuitjs", "s1", RC, {}, FakeLLM("x"))["source"] == "no_baseline"


def test_session_ids_cannot_escape_the_folder(out):
    assert record_baseline(out, "spice", "../../evil", rc_circuit())
    assert not any(p.name == "evil.json" for p in Path(out).parent.rglob("evil.json"))
