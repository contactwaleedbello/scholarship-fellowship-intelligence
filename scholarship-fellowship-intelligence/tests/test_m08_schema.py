"""M08: optional since/until on a profile field (SP-11) and notes on the AI-use policy (SP-12). Synthetic data only."""
import copy
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_profile as P  # noqa: E402
import sfi_validate as V  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402


def with_dates(since=None, until=None, name="current_role"):
    p = base()
    f = fld("Water engineer")
    if since:
        f["since"] = since
    if until:
        f["until"] = until
    p["fields"][name] = f
    return p


class SinceUntil(unittest.TestCase):  # SP-11
    def errs(self, p):
        return V.validate(p, "candidate-profile")

    def test_year_month_and_day_are_accepted(self):
        for since in ("2021", "2021-03", "2021-03-15"):
            self.assertEqual(self.errs(with_dates(since)), [], since)
        self.assertEqual(self.errs(with_dates("2019", "2021-03")), [])

    def test_bad_forms_and_unreal_dates_are_refused(self):
        for bad in ("March 2021", "2021-3", "2021-13", "2021-02-30", "0000", "21"):
            self.assertTrue(self.errs(with_dates(bad)), bad)
        self.assertTrue(self.errs(with_dates("2021", "2021-13")))

    def test_since_after_until_is_refused(self):
        self.assertTrue(any("after until" in e for e in self.errs(with_dates("2022", "2020"))))
        self.assertTrue(any("after until" in e for e in self.errs(with_dates("2021-06", "2021-03"))))
        self.assertEqual(self.errs(with_dates("2021", "2021-03")), [])  # a year and a month inside it: not a clash

    def test_profile_without_dates_still_validates(self):
        self.assertEqual(self.errs(base()), [])

    def test_readback_shows_the_dates(self):
        t = P.readback(with_dates("2021-03"))
        self.assertIn("current role: Water engineer, since 2021-03", t)
        self.assertIn("2019 to 2021", P.readback(with_dates("2019", "2021")))

    def test_diff_shows_a_changed_date_for_the_candidate_to_confirm(self):
        old, new = with_dates("2021"), with_dates("2020")
        new["profile_version"], new["updated_on"] = 2, "2026-12-01"
        d = P.diff(old, new)
        self.assertEqual([c["change"] for c in d["changes"]], ["DATES"])
        self.assertEqual(len(d["confirm_with_candidate"]), 1)
        self.assertEqual(d["problems"], [])

    def test_diff_with_the_same_dates_shows_nothing(self):
        old, new = with_dates("2021"), with_dates("2021")
        new["profile_version"], new["updated_on"] = 2, "2026-12-01"
        self.assertEqual(P.diff(old, new)["changes"], [])


class PolicyNotes(unittest.TestCase):  # SP-12
    def rec(self, **kw):
        r = {"schema_version": "1.0", "opportunity_id": "synth-prog", "cycle": "2027", "state": "NOT_YET_CHECKED"}
        r.update(kw)
        return r

    def test_notes_are_accepted_and_must_not_be_empty(self):
        self.assertEqual(V.validate(self.rec(notes="Ask the programme about editing help."), "ai-use-policy"), [])
        self.assertTrue(V.validate(self.rec(notes=""), "ai-use-policy"))
        self.assertTrue(V.validate(self.rec(notes=5), "ai-use-policy"))
        self.assertEqual(V.validate(self.rec(), "ai-use-policy"), [])


if __name__ == "__main__":
    unittest.main()
