"""M08: fixes for the independent review of the ADV-M07 fixes (RV8-01 to RV8-15). Synthetic data only; no network."""
import copy
import json
import os
import sys
import tempfile
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_fetch as F  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_profile as P  # noqa: E402
from test_m05_gates import bundle, gate  # noqa: E402


def urls(t):
    return [k for kind, k, _ in C.find(t) if kind in ("URL", "DOI")]


class Speed(unittest.TestCase):  # RV8-01
    def test_dotted_marks_do_not_hang(self):
        t = "a\u0301.\u0301" * 8000  # 32,000 characters: 31 seconds before the fix
        start = time.time()
        C.find(t)
        G._link_sure(t)
        G._link_maybe(t)
        self.assertLess(time.time() - start, 3)


class LinkEdges(unittest.TestCase):  # RV8-07, -08, -11
    def test_crlf_does_not_cut_a_link(self):
        self.assertEqual(urls("https://a.example.org/reports/\r\nfakestudy-2020"), ["https://a.example.org/reports/fakestudy-2020"])
        self.assertEqual(urls("10.1000/abc-\r\ndef"), ["10.1000/abc-def"])

    def test_smart_quotes_and_cjk_punctuation_are_not_part_of_a_link(self):
        for t in ["\u201chttps://a.example.org/x\u201d", "https://a.example.org/x\u2019s", "\u89c1 https://a.example.org/x\uff0c\u7136\u540e",
                  "https://a.example.org/x\u3002", "\u89c1https://a.example.org/x"]:
            self.assertEqual(urls(t), ["https://a.example.org/x"], t)

    def test_rare_script_marks_count(self):  # RV8-11: Chakma vowel signs are outside plane 0
        self.assertEqual(len(urls("see \U00011103\U00011127.\U00011103\U00011127/x now")), 1)


class Placeholders(unittest.TestCase):  # RV8-03, RV8-04
    def test_curly_apostrophe(self):
        for t in ["[I haven\u2019t written this yet]", "[haven\u2019t finished]", "[hasn\u2019t been written]"]:
            self.assertTrue(G.placeholders(t), t)

    def test_quotation_rule(self):
        self.assertEqual(G.placeholders('He wrote "the [pending] decision" in the quote.'), [])
        self.assertEqual(G.placeholders("She said, \u201cthe [unfinished] project\u2026\u201d"), [])
        for t in ['"[Not written yet]"', "\u201c[to do: methods]\u201d", "'[not written]'", 'He said "x" and [pending] y.']:
            self.assertTrue(G.placeholders(t), t)

    def test_todo_brackets_count_inside_quotes(self):
        self.assertTrue(G.placeholders('Text "with [TODO] inside" here.'))


class G13NoText(unittest.TestCase):  # RV8-05
    def b(self, policy_actions):
        b = bundle()
        b["ai_use_policy"] = {"schema_version": "1.0", "opportunity_id": b["opportunity"]["opportunity_id"],
                              "cycle": b["opportunity"]["cycle"], "state": "CHECKED_RESTRICTED",
                              "policy_quote": "q", "source_id": "SRC-SYN-01", "checked_on": "2026-12-01",
                              "disclosure_required": True, "actions": policy_actions}
        e = copy.deepcopy(b["assistance_log"][0]) if b.get("assistance_log") else {}
        e.update(entry_id="e-1", mode="MINIMUM", policy_action="NO_APPLICATION_TEXT", action="Checked a deadline")
        b["assistance_log"] = [e]
        return b

    def test_exempted_entries_are_listed_for_review(self):
        g = gate(self.b([{"action": "edit grammar and spelling", "permitted": "YES", "quote": "q"}]), "G13")
        self.assertEqual(g["status"], "PASS", g["detail"])
        self.assertIn("e-1", g["detail"])
        self.assertIn("Review must check", g["detail"])

    def test_policy_that_marks_the_name_no_wins(self):
        g = gate(self.b([{"action": "NO_APPLICATION_TEXT", "permitted": "NO", "quote": "q"}]), "G13")
        self.assertEqual(g["status"], "FAIL", g["detail"])


class SpecialNames(unittest.TestCase):  # RV8-02
    def test_personal_facts_next_to_a_subject_word_are_flagged(self):
        for k in ["disability_study_adjustments", "dyslexia_study_support", "religion_society_member", "belief_system",
                  "lgbt_society", "disability_experience", "faith_society_president", "disability_course_adjustments"]:
            self.assertTrue(P._special_name(k), k)

    def test_subjects_and_activities_are_still_not_flagged(self):
        for k in ["medical_degree", "political_science_degree", "criminal_law_internship",
                  "genetics_research_experience", "refugee_camp_volunteering", "public_health_degree",
                  "religious_studies_degree"]:
            self.assertFalse(P._special_name(k), k)


class IdValues(unittest.TestCase):  # RV8-06, RV8-10
    def test_non_breaking_and_thin_spaces(self):
        for v in ["123\u00a0456\u00a0789", "123\u2009456\u2009789", "123\t456\t789"]:
            self.assertTrue(P._id_value(v), repr(v))

    def test_public_reference_numbers_are_not_ids(self):
        for v in ["ORCID 0000-0002-1825-0097", "ISBN 978-3-16-148410-0", "Grant EP/T012345/1", "Funding 150 000 000 USD",
                  "GBP 250 000 000"]:
            self.assertFalse(P._id_value(v), v)
        for v in ["AB1234567", "QQ 12 34 56 C", "Passport 12345678", "123 456 789"]:
            self.assertTrue(P._id_value(v), v)


class WaiterState(unittest.TestCase):  # RV8-12
    def test_failed_serialising_leaves_the_state_file_whole(self):
        p = os.path.join(tempfile.mkdtemp(), "s.json")
        wait = F._waiter(p, lambda x: None, lambda: 1.0)
        wait("host", 10)
        before = open(p).read()
        from unittest import mock
        with mock.patch.object(F.json, "dumps", side_effect=ValueError("boom")):
            with self.assertRaises(ValueError):
                wait("host", 10)
        self.assertEqual(open(p).read(), before)
        self.assertEqual(json.loads(before)["host"]["gap"], 10)


class StaleName(unittest.TestCase):  # RV8-15a
    def test_stale_check_finds_a_field_written_in_camel_case(self):
        from test_m06_profile import base, fld
        for name in ("current_role", "currentRole"):
            p = base()
            p["fields"][name] = fld("Engineer", on="2020-01-01")
            flags = [(f["flag"], f["field"]) for f in P.check(p, "2026-12-01")["flags"]]
            self.assertIn(("STALE", name), flags, name)


if __name__ == "__main__":
    unittest.main()
