import os
import tempfile
import unittest

from agent.feedback import explainer as de
from agent.feedback.explainer import DiffItem


SPEC = {"circuit": "rc_low_pass", "cutoff_hz": 1000, "gain": 1}
BASE = {"circuit_type": "rc_low_pass", "spec": SPEC, "component_count": 4}


def R1_change():
    return DiffItem("R1", "changed", "resistance", 10000, 1000, "ohm")


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0
        self.last_prompt = ""

    def __call__(self, prompt):
        self.calls += 1
        self.last_prompt = prompt
        r = self.replies.pop(0) if self.replies else self.replies_default
        if isinstance(r, Exception):
            raise r
        return r

    replies_default = ""


class NumberTests(unittest.TestCase):
    def test_fmt_si(self):
        self.assertEqual(de.fmt_si(10000), "10k")
        self.assertEqual(de.fmt_si(4.7e-6), "4.7u")
        self.assertEqual(de.fmt_si(0), "0")

    def test_parse_units(self):
        self.assertEqual(de.parse_numbers("10k"), [10000.0])
        self.assertEqual(de.parse_numbers("10 kohm"), [10000.0])
        self.assertEqual(de.parse_numbers("10 kΩ"), [10000.0])
        self.assertAlmostEqual(de.parse_numbers("4.7uF")[0], 4.7e-6)
        self.assertEqual(de.parse_numbers("2.2Meg"), [2.2e6])
        self.assertEqual(de.parse_numbers("-90.0%"), [-90.0])
        self.assertEqual(de.parse_numbers("5 resistors"), [5.0])

    def test_pct_and_ratio(self):
        i = R1_change()
        self.assertAlmostEqual(i.pct_change, -90.0)
        self.assertAlmostEqual(i.ratio, 0.1)

    def test_pct_none_when_not_numeric_or_zero_old(self):
        self.assertIsNone(DiffItem("U1", "changed", "type", "LM741", "LM358").pct_change)
        self.assertIsNone(DiffItem("R2", "changed", "resistance", 0, 5).pct_change)

    def test_bad_kind(self):
        with self.assertRaises(ValueError):
            DiffItem("R1", "edited")


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.items = [R1_change()]

    def test_accepts_numbers_from_diff_in_any_format(self):
        for txt in ["R1 went from 10k to 1k.",
                    "R1 went from 10000 ohm to 1000 ohm.",
                    "R1 went from 10 kΩ to 1 kΩ, a drop of 90%.",
                    "R1 dropped by 90.0 percent."]:
            ok, bad = de.check_numbers(txt, self.items, SPEC)
            self.assertTrue(ok, (txt, bad))

    def test_rejects_invented_number(self):
        ok, bad = de.check_numbers("The cutoff moves to about 1.6 kHz.", self.items, SPEC)
        self.assertFalse(ok)
        self.assertIn(1600.0, bad)

    def test_rejects_rounded_far_off(self):
        ok, _ = de.check_numbers("R1 dropped by 85%.", self.items, SPEC)
        self.assertFalse(ok)

    def test_label_digits_are_not_numbers(self):
        ok, bad = de.check_numbers("R1 and C12 are involved.", [DiffItem("R1", "changed", "r", 1, 2),
                                                               DiffItem("C12", "removed", old=5)], None)
        self.assertTrue(ok, bad)

    def test_spec_numbers_allowed(self):
        ok, _ = de.check_numbers("You asked for a 1 kHz cutoff.", self.items, SPEC)
        self.assertTrue(ok)

    def test_list_markers_ignored(self):
        ok, _ = de.check_numbers("1. R1 went from 10k to 1k.", self.items, SPEC)
        self.assertTrue(ok)

    def test_no_numbers_is_ok(self):
        ok, _ = de.check_numbers("R1 became smaller, so the cutoff likely rises.", self.items, SPEC)
        self.assertTrue(ok)


class RuleTests(unittest.TestCase):
    def test_no_baseline_skips_llm(self):
        llm = FakeLLM("x")
        r = de.explain_changes(None, [R1_change()], llm)
        self.assertEqual(r["source"], "no_baseline")
        self.assertEqual(r["text"], de.NO_BASELINE_MSG)
        self.assertEqual(llm.calls, 0)

    def test_no_change_skips_llm(self):
        llm = FakeLLM("x")
        r = de.explain_changes(BASE, [], llm)
        self.assertEqual(r["source"], "no_change")
        self.assertEqual(llm.calls, 0)

    def test_huge_diff_skips_llm(self):
        items = [DiffItem(f"R{i}", "removed", old=i) for i in range(6)]  # 6 > max(5, 2)
        llm = FakeLLM("x")
        r = de.explain_changes(BASE, items, llm)
        self.assertEqual(r["source"], "huge_diff")
        self.assertIn("different circuit", r["text"])
        self.assertIn(de.DISCLAIMER, r["text"])
        self.assertEqual(llm.calls, 0)

    def test_threshold_scales_with_baseline_size(self):
        big = dict(BASE, component_count=40)  # threshold 20
        items = [DiffItem(f"R{i}", "removed", old=i) for i in range(12)]
        llm = FakeLLM("R0 and others were removed.")
        r = de.explain_changes(big, items, llm)
        self.assertNotEqual(r["source"], "huge_diff")

    def test_good_answer_gets_disclaimer_appended(self):
        llm = FakeLLM("R1 went from 10k to 1k, so the cutoff likely rises.")
        r = de.explain_changes(BASE, [R1_change()], llm)
        self.assertEqual(r["source"], "llm")
        self.assertTrue(r["text"].endswith(de.DISCLAIMER))
        self.assertEqual(r["text"].count(de.DISCLAIMER), 1)

    def test_disclaimer_not_duplicated(self):
        llm = FakeLLM("R1 went from 10k to 1k. " + de.DISCLAIMER)
        r = de.explain_changes(BASE, [R1_change()], llm)
        self.assertEqual(r["text"].count(de.DISCLAIMER), 1)

    def test_bad_number_retries_then_succeeds(self):
        llm = FakeLLM("The cutoff is now 1.6 kHz.", "R1 went from 10k to 1k.")
        r = de.explain_changes(BASE, [R1_change()], llm)
        self.assertEqual((r["source"], r["attempts"], llm.calls), ("llm", 2, 2))

    def test_bad_number_twice_uses_fallback(self):
        llm = FakeLLM("Cutoff 1.6 kHz.", "Cutoff 1.7 kHz.")
        r = de.explain_changes(BASE, [R1_change()], llm)
        self.assertEqual(r["source"], "fallback")
        self.assertNotIn("1.6", r["text"])
        self.assertIn("R1: resistance changed from 10kohm to 1kohm", r["text"])
        self.assertTrue(r["text"].endswith(de.DISCLAIMER))

    def test_empty_reply_retries(self):
        llm = FakeLLM("", "R1 went from 10k to 1k.")
        r = de.explain_changes(BASE, [R1_change()], llm)
        self.assertEqual(r["source"], "llm")

    def test_llm_exception_falls_back(self):
        llm = FakeLLM(RuntimeError("ollama down"))
        r = de.explain_changes(BASE, [R1_change()], llm)
        self.assertEqual(r["source"], "llm_error")
        self.assertIn("R1", r["text"])
        self.assertEqual(llm.calls, 1)

    def test_prompt_contents(self):
        llm = FakeLLM("R1 went from 10k to 1k.")
        de.explain_changes(BASE, [R1_change()], llm, docstring="R1 and C1 set the cutoff.")
        p = llm.last_prompt
        self.assertIn("rc_low_pass", p)
        self.assertIn("R1 and C1 set the cutoff.", p)
        self.assertIn("R1: resistance changed from 10kohm to 1kohm (-90.0%, ratio 0.1)", p)
        self.assertIn("Do not say whether the circuit still meets", p)

    def test_docstring_number_is_not_allowed(self):
        llm = FakeLLM("The cutoff 159 Hz appears.", "The cutoff 159 Hz appears.")
        r = de.explain_changes(BASE, [R1_change()], llm,
                               docstring="f = 159 Hz for 1k and 1uF")
        self.assertEqual(r["source"], "fallback")


class StoreTests(unittest.TestCase):
    def test_roundtrip_and_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = de.baseline_path("sess 1", d)
            self.assertIsNone(de.load_baseline(path))
            de.save_baseline(path, "rc_low_pass", SPEC, {"elements": []}, component_count=4)
            rec = de.load_baseline(path)
            self.assertEqual(rec["spec"], SPEC)
            self.assertEqual(rec["component_count"], 4)
            de.save_baseline(path, "rl_high_pass", {"x": 1}, {"elements": []})
            self.assertEqual(de.load_baseline(path)["circuit_type"], "rl_high_pass")
            self.assertEqual([f for f in os.listdir(d) if f.endswith(".tmp")], [])

    def test_corrupt_file_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "b.json")
            with open(path, "w") as f:
                f.write("{not json")
            self.assertIsNone(de.load_baseline(path))
            with open(path, "w") as f:
                f.write('{"circuit_type": "x"}')  # missing spec
            self.assertIsNone(de.load_baseline(path))

    def test_session_id_cannot_escape_directory(self):
        p = de.baseline_path("../../etc/passwd", "baselines")
        self.assertEqual(os.path.dirname(p), "baselines")


if __name__ == "__main__":
    unittest.main()
