"""M07 fixes from the independent re-review of M06 (RR7-01 to RR7-16). Synthetic data only; no network."""
import copy
import datetime as dt
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_monitor as M  # noqa: E402
import sfi_profile as P  # noqa: E402
from test_m05_gates import bundle, rehash, add_round2, fixed_high  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402


def v2(p):
    q = copy.deepcopy(p)
    q["profile_version"], q["updated_on"] = 2, "2026-12-01"
    return q


class SensitivityOnEveryField(unittest.TestCase):  # RR7-01
    def test_value_changed_and_sensitivity_lowered_is_a_problem(self):
        old = base()
        new = v2(old)
        new["fields"]["citizenship"] = fld("Synthland", "NORMAL", on="2026-12-01")
        new["history"] = [{"field": "citizenship", "old_value": "Synthetica", "changed_on": "2026-12-01",
                           "reason": "dual citizen"}]
        d = P.diff(old, new)
        self.assertIn("SENSITIVITY", [c["change"] for c in d["changes"] if c["field"] == "citizenship"])
        self.assertTrue(any("the catalogue says at least SENSITIVE" in x for x in d["problems"]), d["problems"])
        p = copy.deepcopy(new)
        p["fields"]["citizenship"]["sensitivity"] = "NORMAL"
        self.assertIn("SENSITIVITY_LOW", P.check(p, "2026-12-13")["blocking"])

    def test_raised_sensitivity_with_a_changed_value_is_not_a_problem(self):
        old = base()
        new = v2(old)
        new["fields"]["current_role"] = fld("Hydrologist", "SENSITIVE", on="2026-12-01")
        new["history"] = [{"field": "current_role", "old_value": "Site engineer", "changed_on": "2026-12-01",
                           "reason": "promotion"}]
        self.assertEqual(P.diff(old, new)["problems"], [])


    def test_lowered_with_no_history_for_a_field_not_in_the_catalogue(self):
        old = base()
        old["fields"]["club_role"] = fld("Treasurer", "SENSITIVE")
        new = v2(old)
        new["fields"]["club_role"] = fld("Chair", "NORMAL", on="2026-12-01")
        new["history"] = [{"field": "club_role", "old_value": "Treasurer", "changed_on": "2026-11-30", "reason": "elected"}]
        self.assertTrue(any("sensitivity lowered" in x for x in P.diff(old, new)["problems"]))

    def test_name_guess_only_warns(self):
        p = base()
        p["fields"]["religious_beliefs"] = fld("synthetic")  # a name guess, not a catalogue field
        r = P.check(p, "2026-12-13")
        self.assertIn("SENSITIVITY_LOW", [f["flag"] for f in r["flags"]])
        self.assertNotIn("SENSITIVITY_LOW", r["blocking"])


class IdentityValues(unittest.TestCase):  # RR7-02, -03, -04
    def test_degree_years_dates_links_and_dois_are_not_ids(self):
        for v in ["BSc 2019-2023", "MSc 2021-2022", "PhD 2019 2023", "09/2019-06/2023", "01.09.2019-30.06.2023",
                  "10.48550/arxiv.1706.03762", "https://example.org/a/123456789", "2019-2020-2021", 2022,
                  "sections 2.1.3.4/2.1.3.5"]:
            self.assertFalse(P._id_value(v), v)

    def test_id_numbers_with_words_or_spaces_are_ids(self):
        for v in ["Passport A1234567", "NI QQ 12 34 56 C", "Student ID 12345678", "AB1234567", "123 456 789",
                  "passport no. 1234567", "Licence: 7654321"]:
            self.assertTrue(P._id_value(v), v)

    def test_check_flags_a_degree_range_no_more(self):
        p = base()
        p["fields"]["highest_degree_subject"] = fld("BSc 2019-2023 Civil engineering")
        self.assertNotIn("FORBIDDEN", [f["flag"] for f in P.check(p, "2026-12-13")["flags"]])


class FieldNames(unittest.TestCase):  # RR7-05, RR7-11
    def test_special_category_names(self):
        for k in ["immigration_status", "refugee_status", "asylum_claim", "hiv_status", "genetic_condition",
                  "biometric_data", "dyslexia", "caste", "religious_beliefs", "health_condition", "medical_history"]:
            self.assertTrue(P._special_name(k), k)

    def test_ordinary_names_are_not_special_or_forbidden(self):
        cat = P.catalogue()
        for k in ["healthcare_experience", "medical_degree", "public_health_research", "tin_mining_research",
                  "racecar_design"]:
            self.assertFalse(P._special_name(k), k)
            self.assertFalse(P._id_name(k, cat["never_store"]), k)

    def test_ambiguous_id_words_alone_or_with_an_id_end(self):
        cat = P.catalogue()
        for k in ["tin", "pin", "tin_number", "sin_code"]:
            self.assertTrue(P._id_name(k, cat["never_store"]), k)


class CitationLinks(unittest.TestCase):  # RR7-06, -07, -12, -16
    def urls(self, t):
        return [k for kind, k, _ in C.find(t) if kind == "URL"]

    def test_reference_list_lines_are_not_joined(self):
        t = "References\nhttps://a.example.org/reports/\nhttps://b.example.org/survey-2021\n"
        self.assertEqual(self.urls(t), ["https://a.example.org/reports/", "https://b.example.org/survey-2021"])
        self.assertEqual(self.urls("https://www.example.org/reports/\nRetrieved 2021"),
                         ["https://www.example.org/reports/"])
        self.assertEqual(self.urls("https://example.org/faq?\nMost people"), ["https://example.org/faq?"])
        self.assertEqual(self.urls("https://example.org/faq?\nmore-info here"), ["https://example.org/faq?"])

    def test_a_real_break_is_still_joined(self):
        self.assertEqual(self.urls("See https://x.example.org/a-\nb/c.pdf now"), ["https://x.example.org/a-b/c.pdf"])

    def test_g5_finds_what_g12_calls_a_link(self):
        for t in ["Source: Example.org/reports/water-2021.pdf", "Gov.example.uk/guidance/water-grants",
                  "bücher.de/studie-2021", "203.0.113.5/report-2021", "пример.рф/заявка"]:
            self.assertEqual(len(self.urls(t)), 1, t)
            self.assertTrue(G._link_sure(t), t)

    def test_names_that_are_not_links(self):
        for t in ["built with node.js/express", "vue.js/nuxt", "B.Sc/BEng", "St.Andrews/Edinburgh",
                  "See sections 2.1.3.4/2.1.3.5"]:
            self.assertEqual(self.urls(t), [], t)

    def test_many_links_stay_fast(self):
        t = "\n".join(f"see www.s{i}.example.org/x" for i in range(20000))
        start = time.monotonic()
        self.assertEqual(len(C.find(t)), 20000)
        self.assertLess(time.monotonic() - start, 5)


class NoLinksRule(unittest.TestCase):  # RR7-09, RR7-10
    def verdict(self, t):
        return "FAIL" if G._link_sure(t) else "HOLD" if G._link_maybe(t) else "PASS"

    def test_section_and_version_numbers_pass(self):
        for t in ["See sections 2.1.3.4/2.1.3.5 of the call.", "Versions 1.2.0.0/1.2.0.1 were compared.",
                  "Section 2.1.3.4 says so."]:
            self.assertEqual(self.verdict(t), "PASS", t)

    def test_ip_addresses_and_non_ascii_endings(self):
        self.assertEqual(self.verdict("Apply at пример.рф/заявка today."), "FAIL")
        self.assertEqual(self.verdict("Apply at 203.0.113.5:8443 today."), "FAIL")
        self.assertEqual(self.verdict("Apply at 203.0.113.5/form today."), "FAIL")
        self.assertEqual(self.verdict("Apply at 203.0.113.5 today."), "HOLD")
        self.assertEqual(self.verdict("built with node.js/express"), "HOLD")


class TextAddedNeedsAReviewedDocument(unittest.TestCase):  # RR7-08
    def test_new_document_repeating_the_quote_does_not_count(self):
        quote = "I lead a team of four."
        b = fixed_high(add_round2(bundle()), quote, fix_kind="TEXT_ADDED")
        rehash(b)
        b["documents"].append({"document_id": "cover-note", "text": "Summary. " + quote, "type": "OTHER"})
        for r in b["review_reports"]:
            if r["round"] == 2:
                r["documents_sha256"] = G.doc_hashes(b)
        g = next(x for x in G.run(b)["gates"] if x["gate"] == "G8")
        self.assertEqual(g["status"], "HOLD", g["detail"])
        self.assertIn("cover-note", g["detail"])


class MonitorState(unittest.TestCase):  # RR7-13, RR7-14
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_bad_text_file_is_dropped_not_a_crash(self):
        with open(os.path.join(self.d, M.STATE), "w") as f:
            json.dump({"https://a.example.org/x": {"last_attempt": "2026-12-01", "visible_sha256": "x",
                                                   "text_file": 5},
                       "https://b.example.org/y": {"last_attempt": "2026-12-01", "text_file": "../../etc/passwd"}}, f)
        s = M.load_state(self.d)
        self.assertNotIn("text_file", s["https://a.example.org/x"])
        self.assertNotIn("text_file", s["https://b.example.org/y"])

    def test_plan_uses_min_interval_and_the_fetchers_host_key(self):
        w = {"approved_on": "2026-12-01", "days": 7,
             "pages": [{"url": "https://a.example.org/1", "label": "1"}, {"url": "https://A.example.org./2", "label": "2"},
                       {"url": "https://a.example.org/3", "label": "3"}]}
        p = M.plan(w, {}, dt.date(2026, 12, 10), 30.0)
        self.assertEqual(p["hosts"], {"a.example.org": 3})
        self.assertEqual(p["minimum_seconds"], 150.0)
        self.assertEqual(p["min_interval"], 30.0)


if __name__ == "__main__":
    unittest.main()
