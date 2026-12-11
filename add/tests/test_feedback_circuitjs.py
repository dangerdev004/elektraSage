import unittest
from pathlib import Path
import warnings

from agent.feedback import explainer as de
from agent.feedback import circuitjs_diff as dd

warnings.simplefilter("ignore")
from agent.circuits.rl_lowpass import rl_lowpass  # noqa: E402  (real generator from your repo)

BASE = rl_lowpass(1000.0)
R_LINE = "r 400 160 400 288 0 62.0"
L_LINE = "l 240 160 400 160 0 0.01 0.0"
assert R_LINE in BASE and L_LINE in BASE, "generator output changed; update the test constants"


def edit(text, old, new):
    assert old in text
    return text.replace(old, new)


class DiffTests(unittest.TestCase):
    def test_identical(self):
        self.assertEqual(dd.diff_dumps(BASE, BASE), [])

    def test_header_and_scope_changes_ignored(self):
        cur = BASE.replace("$ 1 5.067084925144828e-07", "$ 1 9.9e-07")
        cur = cur.replace("o 0 64 0 2", "o 0 32 0 2")
        self.assertEqual(dd.diff_dumps(BASE, cur), [])

    def test_component_count(self):
        self.assertEqual(dd.component_count(BASE), 3)  # sweep source, inductor, resistor

    def test_value_change(self):
        items = dd.diff_dumps(BASE, edit(BASE, R_LINE, "r 400 160 400 288 0 6.2"))
        self.assertEqual(len(items), 1)
        i = items[0]
        self.assertEqual((i.label, i.kind, i.param, i.old, i.new, i.unit),
                         ("resistor 1", "changed", "resistance", 62.0, 6.2, "ohm"))
        self.assertAlmostEqual(i.pct_change, -90.0)

    def test_two_value_changes(self):
        cur = edit(edit(BASE, R_LINE, "r 400 160 400 288 0 6.2"), L_LINE, "l 240 160 400 160 0 0.1 0.0")
        labels = sorted(i.label for i in dd.diff_dumps(BASE, cur))
        self.assertEqual(labels, ["inductor 1", "resistor 1"])

    def test_removed_component(self):
        items = dd.diff_dumps(BASE, BASE.replace(R_LINE + "\n", ""))
        self.assertEqual([(i.label, i.kind, i.old) for i in items], [("resistor 1", "removed", 62.0)])

    def test_added_component(self):
        cur = BASE.replace("g 400 288 400 320 0", "r 600 400 600 528 0 1000.0\ng 400 288 400 320 0")
        items = dd.diff_dumps(BASE, cur)
        self.assertEqual([(i.label, i.kind, i.new, i.unit) for i in items],
                         [("new resistor 1", "added", 1000.0, "ohm")])

    def test_small_move_is_topology_item(self):
        items = dd.diff_dumps(BASE, edit(BASE, R_LINE, "r 416 160 416 288 0 62.0"))
        self.assertEqual([(i.label, i.kind) for i in items], [("resistor 1", "topology")])
        self.assertIn("moved", items[0].note)

    def test_move_and_value_change_reported_together(self):
        items = dd.diff_dumps(BASE, edit(BASE, R_LINE, "r 416 160 416 288 0 6.2"))
        self.assertEqual(sorted(i.kind for i in items), ["changed", "topology"])

    def test_far_move_is_removed_plus_added(self):
        items = dd.diff_dumps(BASE, edit(BASE, R_LINE, "r 2000 1000 2000 1128 0 62.0"))
        self.assertEqual(sorted(i.kind for i in items), ["added", "removed"])

    def test_wire_changes_are_summed(self):
        items = dd.diff_dumps(BASE, BASE + "w 0 0 16 0 0\nw 16 0 32 0 0\n")
        self.assertEqual([(i.label, i.kind) for i in items], [("wiring", "topology")])
        self.assertIn("0 wire segment(s) removed and 2 added", items[0].note)

    def test_wire_direction_does_not_matter(self):
        a = BASE + "w 0 0 16 0 0\n"
        b = BASE + "w 16 0 0 0 0\n"
        self.assertEqual(dd.diff_dumps(a, b), [])

    def test_dialect_mismatch_raises(self):
        xml = '<cir><r x="0 0 0 16" f="0" r="62"/></cir>'
        with self.assertRaises(ValueError):
            dd.diff_dumps(BASE, xml)

    def test_xml_value_change(self):
        a = '<cir><r x="0 0 0 16" f="0" r="62"/></cir>'
        b = '<cir><r x="0 0 0 16" f="0" r="6.2"/></cir>'
        items = dd.diff_dumps(a, b)
        self.assertEqual([(i.label, i.param, i.old, i.new) for i in items],
                         [("resistor 1", "r", 62.0, 6.2)])


class EndToEnd(unittest.TestCase):
    def test_through_explainer(self):
        items = dd.diff_dumps(BASE, edit(BASE, R_LINE, "r 400 160 400 288 0 6.2"))
        baseline = {"circuit_type": "rl_lowpass", "spec": {"cutoff_hz": 1000},
                    "component_count": dd.component_count(BASE)}
        calls = []

        def llm(prompt):
            calls.append(prompt)
            return "Resistor 1 went from 62 ohm to 6.2 ohm, so the cutoff likely drops."

        r = de.explain_changes(baseline, items, llm, docstring="R sets the cutoff.")
        self.assertEqual(r["source"], "llm")
        self.assertIn("resistor 1: resistance changed from 62ohm to 6.2ohm (-90.0%", calls[0])
        self.assertTrue(r["text"].endswith(de.DISCLAIMER))

    def test_invented_number_still_rejected(self):
        items = dd.diff_dumps(BASE, edit(BASE, R_LINE, "r 400 160 400 288 0 6.2"))
        r = de.explain_changes({"circuit_type": "x", "spec": {}, "component_count": 3}, items,
                               lambda p: "Resistor 1 changed and the cutoff is now 1.6 kHz.")
        self.assertEqual(r["source"], "fallback")

    def test_unrelated_wiring_does_not_make_it_huge(self):
        items = dd.diff_dumps(BASE, BASE + "w 0 0 16 0 0\n")
        r = de.explain_changes({"circuit_type": "x", "spec": {}, "component_count": 3}, items,
                               lambda p: "Some wiring was added, so connections have changed.")
        self.assertEqual(r["source"], "llm")


if __name__ == "__main__":
    unittest.main()


class SessionFlowTests(unittest.TestCase):
    """The same flow /explain-changes runs, for the circuitjs target (no FastAPI, fake model)."""

    def test_edit_is_explained_with_the_generators_docstring(self):
        import tempfile
        from agent.feedback import explain, record_baseline
        prompts = []

        def llm(prompt):
            prompts.append(prompt)
            return "The resistor went from 62 ohm to 6.2 ohm."

        with tempfile.TemporaryDirectory() as out:
            self.assertTrue(record_baseline(out, "circuitjs", "s1",
                                            {"circuit": "rl_lowpass", "arguments": {"cutoff_hz": 1000.0}, "netlist": BASE}))
            cur = BASE.replace(R_LINE, "r 400 160 400 288 0 6.2")
            res = explain(out, "circuitjs", "s1", cur, {"rl_lowpass": rl_lowpass}, llm)
        self.assertEqual((res["source"], res["n_changes"]), ("llm", 1))
        self.assertIn("cutoff_hz", prompts[0])
        self.assertIn(de.DISCLAIMER, res["text"])

    def test_spice_text_against_a_circuitjs_baseline_is_a_message_not_a_crash(self):
        import tempfile
        from agent.feedback import explain, record_baseline
        with tempfile.TemporaryDirectory() as out:
            record_baseline(out, "circuitjs", "s1", {"circuit": "rl_lowpass", "arguments": {}, "netlist": BASE})
            res = explain(out, "circuitjs", "s1", "title\nR1 a b 1k\n.end\n", {}, lambda p: "x")
        self.assertEqual(res["source"], "compare_error")


class RealExportTests(unittest.TestCase):
    """The repo's own tests/*.txt are real CircuitJS exports (custom models, scopes, subcircuits, many part types)."""
    FILES = sorted((Path(__file__).resolve().parents[2] / "tests").glob("*.txt"))

    def test_every_real_export_diffs_cleanly_against_itself(self):
        if not self.FILES:
            self.skipTest("no tests/*.txt exports found")
        for f in self.FILES:
            text = f.read_text(encoding="utf-8", errors="replace")
            self.assertEqual(dd.diff_dumps(text, text), [], f.name)

    def test_a_resistor_edit_in_a_real_export_is_one_change(self):
        import re
        n = 0
        for f in self.FILES:
            text = f.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"(?m)^r (-?\d+ -?\d+ -?\d+ -?\d+ \d+) ([0-9.eE+-]+)\s*$", text)
            if not m:
                continue
            n += 1
            items = dd.diff_dumps(text, text.replace(m.group(0), f"r {m.group(1)} {float(m.group(2)) * 2}", 1))
            self.assertEqual([(i.kind, i.param) for i in items], [("changed", "resistance")], f.name)
        self.assertGreater(n, 0)

    def test_custom_model_edit_is_reported_without_listing_its_body(self):
        f = next((p for p in self.FILES if p.name == "fullrect-ex.txt"), None)
        if f is None:
            self.skipTest("fullrect-ex.txt not found")
        text = f.read_text(encoding="utf-8")
        items = dd.diff_dumps(text, text.replace("DiodeElm\\s3", "DiodeElm\\s9"))
        self.assertEqual([(i.label, i.kind, i.param) for i in items], [("model fullrect", "changed", "definition")])


class LiveStateTests(unittest.TestCase):
    """Capacitor voltage and inductor current are rewritten every simulation step; they are not user edits."""

    def test_capacitor_voltage_drift_is_not_a_change(self):
        from agent.circuits import phase_shift_oscillator
        base = phase_shift_oscillator()
        drift = base.replace("5e-07 11.203419848405368", "5e-07 3.3").replace("5e-07 2.5297194011701425", "5e-07 -1.2")
        self.assertEqual(dd.diff_dumps(base, drift), [])

    def test_real_edit_is_still_the_only_change_when_state_drifts(self):
        from agent.circuits import phase_shift_oscillator
        base = phase_shift_oscillator()
        cur = base.replace("5e-07 11.203419848405368", "5e-07 3.3").replace("31900.000000000004", "63800.0")
        items = dd.diff_dumps(base, cur)
        self.assertEqual([(i.label, i.param) for i in items], [("resistor 4", "resistance")])

    def test_inductor_current_drift_is_not_a_change(self):
        self.assertEqual(dd.diff_dumps(BASE, BASE.replace(L_LINE, "l 240 160 400 160 0 0.01 0.37")), [])


class RewrittenByCircuitJSTests(unittest.TestCase):
    """What a real workspace did to the generator's text (seen in a user's log): capacitor lines gained default fields and
    flag bits, the op-amp line gained a field and a live value, numbers lost their '.0'."""

    @staticmethod
    def rewrite(text):
        out = []
        for line in text.split("\n"):
            t = line.split()
            if t and t[0] == "c":
                line = f"c {t[1]} {t[2]} {t[3]} {t[4]} 4 {t[6]} {float(t[7]) * 0.5} 0.001 0"
            elif t and t[0] == "a":
                line = f"a {t[1]} {t[2]} {t[3]} {t[4]} 8 15 -15 1000000 0.4129 0 100000"
            elif t and t[0] == "r":
                line = " ".join(t[:6]) + f" {int(float(t[6]))}" if float(t[6]) == int(float(t[6])) else line
            out.append(line)
        return "\n".join(out)

    def setUp(self):
        from agent.circuits import phase_shift_oscillator
        self.gen = phase_shift_oscillator()
        self.rw = self.rewrite(self.gen)
        self.edit = self.rw.replace(" 31900.000000000004", " 63800").replace("r 400 320 496 320 0 31900", "r 400 320 496 320 0 63800")

    def test_the_rewrite_really_looks_different_to_the_old_diff_rules(self):
        # flags 0 -> 4 / 8 are not state: against the generator's text they still differ (that is why a snapshot is needed)
        self.assertGreater(len(dd.diff_dumps(self.gen, self.rw)), 0)

    def test_with_the_import_snapshot_only_the_edit_is_reported(self):
        import tempfile
        from agent.feedback import explain, record_baseline, record_workspace_baseline
        with tempfile.TemporaryDirectory() as out:
            self.assertTrue(record_baseline(out, "circuitjs", "s1", {"circuit": "phase_shift_oscillator", "arguments": {}, "netlist": self.gen}))
            self.assertTrue(record_workspace_baseline(out, "circuitjs", "s1", self.rw))
            res = explain(out, "circuitjs", "s1", self.edit, {}, lambda p: "The feedback resistor went from 31.9k to 63.8k ohm.")
        self.assertEqual((res["n_changes"], res["source"]), (1, "llm"))
        self.assertEqual(len(res["changes"]), 1)

    def test_without_the_snapshot_flag_bits_added_by_circuitjs_are_not_reported(self):
        import tempfile
        from agent.feedback import explain, record_baseline
        with tempfile.TemporaryDirectory() as out:
            record_baseline(out, "circuitjs", "s1", {"circuit": "phase_shift_oscillator", "arguments": {}, "netlist": self.gen})
            res = explain(out, "circuitjs", "s1", self.edit, {}, lambda p: "The feedback resistor went from 31.9k to 63.8k ohm.")
        self.assertEqual((res["n_changes"], res["source"]), (1, "llm"))

    def test_a_new_generation_drops_the_old_snapshot(self):
        import tempfile
        from agent.feedback import explain, record_baseline, record_workspace_baseline
        with tempfile.TemporaryDirectory() as out:
            c = {"circuit": "phase_shift_oscillator", "arguments": {}, "netlist": self.gen}
            record_baseline(out, "circuitjs", "s1", c)
            record_workspace_baseline(out, "circuitjs", "s1", self.rw)
            record_baseline(out, "circuitjs", "s1", c)                      # regenerated, not imported yet
            from agent.feedback import session
            self.assertIsNone(session._load_workspace_baseline(out, "circuitjs", "s1"))

    def test_snapshot_needs_a_generated_circuit_first(self):
        import tempfile
        from agent.feedback import record_workspace_baseline
        with tempfile.TemporaryDirectory() as out:
            self.assertFalse(record_workspace_baseline(out, "circuitjs", "s1", self.rw))
