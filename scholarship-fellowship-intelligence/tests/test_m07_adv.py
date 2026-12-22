"""M07 fixes for the adversarial review of M07 (ADV-M07-01 to -16). Synthetic data only; no network."""
import contextlib
import copy
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_dates as D  # noqa: E402
import sfi_fetch as F  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_monitor as M  # noqa: E402
import sfi_profile as P  # noqa: E402
from test_m05_gates import bundle  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402


def urls(t):
    return [k for kind, k, _ in C.find(t) if kind in ("URL", "DOI")]


class LineJoin(unittest.TestCase):  # ADV-M07-01
    def test_broken_links_are_joined_whole(self):
        self.assertEqual(urls("See https://example.org/annual-\nreport for details."), ["https://example.org/annual-report"])
        self.assertEqual(urls("See https://example.org/water_\nquality now."), ["https://example.org/water_quality"])
        self.assertEqual(urls("Doi: 10.1000/abc-\ndef was cited."), ["10.1000/abc-def"])
        self.assertEqual(urls("See https://example.org/reports/\nfakestudy for the data."),
                         ["https://example.org/reports/fakestudy"])

    def test_list_items_names_and_new_links_are_not_joined(self):
        self.assertEqual(urls("11. WHO. https://www.example.int/reports/\n12. Okafor A. 2021"),
                         ["https://www.example.int/reports/"])
        self.assertEqual(urls("https://www.example.org/reports/\nRetrieved 2021"), ["https://www.example.org/reports/"])
        self.assertEqual(urls("https://a.example.org/r/\nhttps://b.example.org/s"),
                         ["https://a.example.org/r/", "https://b.example.org/s"])


class Scripts(unittest.TestCase):  # ADV-M07-08
    def test_caseless_scripts_and_ip_with_port(self):
        for t in ["See 例子.中国/报告 for data", "See مثال.مصر/report for data", "See उदाहरण.भारत/report",
                  "Apply via 203.0.113.5:8080 today"]:
            self.assertEqual(len(urls(t)), 1, t)
            self.assertTrue(G._link_sure(t), t)
        self.assertEqual(urls("v 1.2.3.456 and 2.1.3.4/2.1.3.5"), [])


class SpecialCategory(unittest.TestCase):  # ADV-M07-02, -06, -07
    def v2(self, p):
        q = copy.deepcopy(p)
        q["profile_version"], q["updated_on"] = 2, "2026-12-01"
        return q

    def test_special_category_is_never_lowered_in_place(self):
        old = base()
        old["fields"]["wellbeing_note"] = fld("synthetic condition", "SPECIAL_CATEGORY")
        new = self.v2(old)
        new["fields"]["wellbeing_note"] = fld("synthetic condition, managed", "NORMAL", on="2026-12-01")
        new["history"] = [{"field": "wellbeing_note", "old_value": "synthetic condition", "changed_on": "2026-12-01",
                           "reason": "update"}]
        self.assertTrue(any("SPECIAL_CATEGORY lowered" in x for x in P.diff(old, new)["problems"]))

    def test_renamed_field_keeps_its_level(self):
        old = base()
        old["fields"]["disability_or_adjustments"] = fld("extra time", "SPECIAL_CATEGORY")
        new = self.v2(old)
        del new["fields"]["disability_or_adjustments"]
        new["fields"]["study_adjustments"] = fld("extra time", "NORMAL", on="2026-12-01")
        new["history"] = [{"field": "disability_or_adjustments", "old_value": "extra time",
                           "changed_on": "2026-12-01", "reason": "renamed"}]
        self.assertTrue(any("removed field disability_or_adjustments" in x for x in P.diff(old, new)["problems"]))

    def test_catalogue_level_found_whatever_the_key_case(self):
        for key in ("Citizenship", "fundingNeed"):
            p = base()
            name = {"Citizenship": "citizenship", "fundingNeed": "funding_need"}[key]
            p["fields"][key] = dict(p["fields"].pop(name), sensitivity="NORMAL")
            self.assertIn("SENSITIVITY_LOW", P.check(p, "2026-12-13")["blocking"], key)

    def test_names(self):
        for k in ["health_condition_affecting_study", "medical_needs_at_work", "chronic_condition", "tribe",
                  "tribal_affiliation", "lgbtq_status", "medication", "medical_history", "mental_health"]:
            self.assertTrue(P._special_name(k), k)
        for k in ["genetics_research_experience", "political_science_degree", "criminal_law_internship",
                  "refugee_camp_volunteering", "teaching_aids_project", "immigration_law_course",
                  "global_health_policy"]:
            self.assertFalse(P._special_name(k), k)


class IdValues(unittest.TestCase):  # ADV-M07-04, -05
    def test_amounts_and_counts_are_not_ids(self):
        for v in ["Reached by 1500000 people in 2022", "Managed a GBP 250 000 budget",
                  "Grant of USD 1 500 000 over 3 years", "Population of 2 500 000", "Documented 1200000 downloads",
                  "Visa 2019-2023"]:
            self.assertFalse(P._id_value(v), v)

    def test_more_id_words(self):
        for v in ["Student number 12345678", "Tax number 12345678", "Registration number 12345678",
                  "Passport's number 12345678", "QQ123456C"]:
            self.assertTrue(P._id_value(v), v)


class Placeholders(unittest.TestCase):  # ADV-M07-09
    def test_notes_and_quotes(self):
        for t in ["[I haven't written this yet]", "[TO DO: methods]", "[Placeholder]", "[still need to write this]",
                  "[pending]", "[unfinished]"]:
            self.assertTrue(G.placeholders(t), t)
        for t in ["We built a dam [to be completed in 2028] in my district.",
                  'My mentor said the project was "[not yet complete]" when I joined.']:
            self.assertFalse(G.placeholders(t), t)


class G13NoText(unittest.TestCase):  # ADV-M07-10
    def g13(self, state, entry):
        b = {"ai_use_policy": {"state": state, "actions": [{"action": "grammar", "permitted": "YES"}]},
             "assistance_log": [entry]}
        return G.g13(b)["status"]

    def test_no_text_entries(self):
        e = {"entry_id": "LOG-1", "mode": "MINIMUM", "action": "word-count check", "policy_action": G.NO_TEXT}
        self.assertEqual(self.g13("CHECKED_RESTRICTED", e), "PASS")
        self.assertEqual(self.g13("CHECKED_BANNED", e), "FAIL")
        self.assertEqual(self.g13("CHECKED_RESTRICTED", dict(e, mode="COACH")), "FAIL")


class G3Offline(unittest.TestCase):  # ADV-M07-12
    def g3(self, change):
        b = bundle()
        b["offline"] = True
        change(b)
        return G.g3(b)["status"]

    def test_known_problems_fail_offline(self):
        self.assertEqual(self.g3(lambda b: b["opportunity"].update(fraud_flags=["fee"])), "FAIL")
        self.assertEqual(self.g3(lambda b: b["opportunity"].update(deadline={"date": "2000-01-01"})), "FAIL")
        self.assertEqual(self.g3(lambda b: b["opportunity"].update(checked_on="2099-01-01")), "FAIL")
        self.assertEqual(self.g3(lambda b: None), "HOLD")


class SmallOnes(unittest.TestCase):  # ADV-M07-13 to -16
    def test_add_days_range(self):
        with self.assertRaises(ValueError):
            D.add_days("9999-12-31", 1)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(D.main(["add-days", "--date", "0001-01-01", "--days", "-1"]), 2)

    def test_monitor_state_dates(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, M.STATE), "w") as f:
            json.dump({"https://a.example.org/x": {"last_attempt": "yesterday"},
                       "https://b.example.org/y": {"last_attempt": "2027-12-17"}}, f)
        s = M.load_state(d)
        self.assertNotIn("last_attempt", s["https://a.example.org/x"])
        import datetime as dt
        page = {"url": "https://b.example.org/y", "label": "y"}
        self.assertTrue(M.due(page, s, dt.date(2026, 12, 17), 7))

    def test_unwritable_home_is_bad_state_not_network(self):
        with mock.patch.object(F, "_account_home", return_value="/proc/1"):
            with self.assertRaises(F.Stop) as cm:
                F.fetch("https://a.example.org/x", tempfile.mkdtemp(), opener=lambda u: (404, {}, b""))
        self.assertEqual(cm.exception.status, "BAD_STATE")


if __name__ == "__main__":
    unittest.main()
