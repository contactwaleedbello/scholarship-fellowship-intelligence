"""M07: tests for mutants that survived mutation run 2 (M07/eval/mutation/run-2.txt). Synthetic data only."""
import copy
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "fixtures"))
import sfi_dates as D  # noqa: E402
import sfi_fetch as F  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_portfolio as P  # noqa: E402
import sfi_store as S  # noqa: E402
import sfi_validate as V  # noqa: E402
from test_m05_gates import add_round2, bundle, fixed_high, gate, rehash  # noqa: E402
from test_m05_portfolio import PortfolioBase, opp, track  # noqa: E402

QUOTE = "I lead a team of four."


class Store(unittest.TestCase):
    def test_double_dot_inside_a_name_is_refused(self):
        with self.assertRaises(S.Refused):
            S._safe("synth..cand", "candidate id")


class ReadyLabel(unittest.TestCase):
    def test_ready_without_input_hash_names_the_missing_field(self):
        rep = G.run(bundle())
        for g in rep["gates"]:
            g["status"], g["detail"] = "PASS", "forged"
        rep["release_label"] = "READY_FOR_CANDIDATE_REVIEW"
        del rep["input_sha256"]
        self.assertTrue(any("input_sha256" in e for e in V.validate(rep, "gate-report")))


class BundleChecks(unittest.TestCase):
    def test_reviewer_set_outside_the_two_allowed_sets_is_refused(self):
        b = rehash(bundle())
        b["required_reviewers"] = ["RV1", "RV2"]
        self.assertTrue(any("must be exactly" in e for e in G.validate_bundle(b)))

    def test_recheck_in_the_same_round_is_refused(self):
        # The schema refuses this before the script's own check runs, so that mutant is equivalent.
        b = fixed_high(add_round2(bundle()), QUOTE, round=2, rechecked_in_round=2)
        self.assertTrue(any("later" in e and "rechecked_in_round" in e for e in G.validate_bundle(rehash(b))))


class Placeholders(unittest.TestCase):
    def test_zero_width_space_inside_a_placeholder_still_fails(self):
        # _norm already strips invisible characters, so the "zero-width placeholder passes" mutant is equivalent.
        b = bundle()
        b["documents"][0]["text"] += " [TO\u200bDO]"
        self.assertEqual(gate(b, "G16")["status"], "FAIL")

    def test_bracket_note_inside_quotes_is_not_a_placeholder(self):  # ADV-M07-09
        self.assertTrue(G.placeholders("Budget [to be added] later."))
        self.assertEqual(G.placeholders('She wrote "the [to be added] clause" in the margin.'), [])


class Sentences(unittest.TestCase):
    def test_semicolon_and_colon_do_not_cut(self):  # ADV-M05-15
        self.assertEqual(len(G._pieces("Aim: Test wells; We tested all.")), 1)

    def test_lower_case_after_a_plain_full_stop_does_not_cut(self):  # RR6-04
        self.assertEqual(len(G._pieces("We won. then we grew.")), 1)


class TextAdded(unittest.TestCase):  # ADV-M06-06
    def test_swapping_in_another_reviewed_text_is_not_new_text(self):
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="TEXT_ADDED")
        essay = next(d for d in b["documents"] if d["document_id"] == "essay")
        b["documents"].append({"document_id": "essay-b", "text": essay["text"] + " A second draft."})
        rehash(b)  # round 1 reviewed both drafts
        essay["text"] = b["documents"][-1]["text"]  # now the essay is a copy of the other reviewed draft
        for r in b["review_reports"]:
            if r["round"] == 2:
                r["documents_sha256"] = G.doc_hashes(b)
        g = next(g for g in G.run(b)["gates"] if g["gate"] == "G8")
        self.assertEqual(g["status"], "HOLD", g["detail"])


class Dates(unittest.TestCase):
    def test_compact_iso_date_is_refused(self):  # ADV-M05-21
        with self.assertRaises(ValueError):
            D._date("20270101", "deadline")


class PageChecks(unittest.TestCase):
    def test_captcha_text_later_on_a_short_page(self):  # ADV-M05-08
        page = "<html><body><p>" + "word " * 150 + "</p><p>Please complete the captcha.</p></body></html>"
        self.assertEqual(F._looks_blocked(page), "BOT_CHECK")

    def test_recaptcha_inside_a_script_does_not_stop_a_real_page(self):  # ADV-M05-12
        page = ("<html><head><script>grecaptcha.ready(function(){})</script></head><body><h1>Fellowship</h1><p>"
                + "words " * 200 + "</p></body></html>")
        self.assertIsNone(F._looks_blocked(page))

    def test_long_sign_in_page_with_a_password_box_and_no_form(self):  # RR6-09
        page = ("<html><head><title>Log in</title></head><body><input type=password><p>"
                + "words " * 500 + "</p></body></html>")
        self.assertEqual(F._looks_blocked(page), "LOGIN_WALL")


class PortfolioEdges(PortfolioBase):
    def test_deadlines_exactly_seven_days_apart_clash(self):
        self.add(opp("synth-a", "2027-02-01"), track("synth-a"))
        self.add(opp("synth-b", "2027-02-08"), track("synth-b"))
        self.assertEqual(len(self.flags(self.run_p(), "CLASH")), 1)

    def test_passed_deadlines_do_not_clash(self):  # ADV-M05-23
        self.add(opp("synth-a", "2026-12-01"), track("synth-a"))
        self.add(opp("synth-b", "2026-12-03"), track("synth-b"))
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "DEADLINE_PASSED")), 2)
        self.assertEqual(self.flags(res, "CLASH"), [])

    def test_weights_must_sum_to_one(self):
        d = {"criteria": {"a": 0.5, "b": 0.4},
             "offers": [{"offer_id": "o1", "name": "A", "source": "x", "scores": {"a": 50, "b": 50}}]}
        with self.assertRaises(ValueError):
            P.offers(copy.deepcopy(d), "2027-04-10")


if __name__ == "__main__":
    unittest.main()
