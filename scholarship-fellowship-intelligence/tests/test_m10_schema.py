"""M10: a note beside a profile value (SK-18), the time zone as published (SK-18), readback of a null (SK-19).
Synthetic data only."""
import copy
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "fixtures"))
import sfi_profile as P  # noqa: E402
import sfi_validate as V  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402
import make_fixtures as F  # noqa: E402


def with_note(note, value="Water engineer", name="current_role"):
    p = base()
    f = fld(value)
    if note is not None:
        f["note"] = note
    p["fields"][name] = f
    return p


class FieldNote(unittest.TestCase):
    def test_note_is_accepted(self):
        self.assertEqual(V.validate(with_note("Contract ends in June."), "candidate-profile"), [])

    def test_empty_type_or_long_note_is_refused(self):
        self.assertTrue(V.validate(with_note(5), "candidate-profile"))
        self.assertTrue(V.validate(with_note("x" * 301), "candidate-profile"))

    def test_profile_without_note_still_validates(self):
        self.assertEqual(V.validate(base(), "candidate-profile"), [])

    def test_readback_shows_the_note(self):
        self.assertIn("your note: Contract ends in June.", P.readback(with_note("Contract ends in June.")))

    def test_diff_shows_a_changed_note_for_the_candidate_to_confirm(self):
        old, new = with_note("a"), with_note("b")
        new["profile_version"], new["updated_on"] = 2, "2026-12-01"
        d = P.diff(old, new)
        self.assertEqual([c["change"] for c in d["changes"]], ["NOTE"])
        self.assertEqual(len(d["confirm_with_candidate"]), 1)

    def test_diff_with_the_same_note_shows_nothing(self):
        old, new = with_note("a"), with_note("a")
        new["profile_version"], new["updated_on"] = 2, "2026-12-01"
        self.assertEqual(P.diff(old, new)["changes"], [])

    def test_a_note_with_an_id_number_is_forbidden(self):
        res = P.check(with_note("Passport AB1234567 on file"), "2026-12-01")
        self.assertTrue(any(f["flag"] == "FORBIDDEN" for f in res["flags"]), res["flags"])
        res = P.check(with_note("Contract ends in June."), "2026-12-01")
        self.assertFalse(any(f["flag"] == "FORBIDDEN" for f in res["flags"]), res["flags"])


class NullReadback(unittest.TestCase):
    def test_a_null_value_is_not_printed_as_none(self):
        t = P.readback(with_note(None, value=None, name="return_obligation_ok"))
        self.assertNotIn("None", t)
        self.assertIn("return obligation ok: not known", t)


class TimezoneAsPublished(unittest.TestCase):
    def opp(self, **dl):
        o = copy.deepcopy(F.OPPORTUNITY)
        o["deadline"] = dict({"date": "2028-06-30", "time": "17:00"}, **dl)
        return o

    def test_accepted_with_ambiguous(self):
        o = self.opp(timezone_ambiguous=True, timezone_as_published="Tessaly time")
        self.assertEqual(V.validate(o, "opportunity"), [])

    def test_empty_or_long_is_refused(self):
        for bad in ("", "x" * 101, 5):
            o = self.opp(timezone_ambiguous=True, timezone_as_published=bad)
            self.assertTrue(V.validate(o, "opportunity"), repr(bad))

    def test_an_iana_zone_alone_still_validates(self):
        self.assertEqual(V.validate(self.opp(timezone="Europe/London"), "opportunity"), [])

    def test_still_refuses_neither_zone_nor_ambiguous(self):
        self.assertTrue(V.validate(self.opp(timezone_as_published="Tessaly time"), "opportunity"))


if __name__ == "__main__":
    unittest.main()
