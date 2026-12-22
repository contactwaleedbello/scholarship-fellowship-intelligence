"""M06 tests for sfi_profile.py (modes 6 and 7). Synthetic profile only: no real candidate data."""
import contextlib
import copy
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_profile as P  # noqa: E402


def fld(value, sens="NORMAL", src="CANDIDATE_STATED", on="2026-11-01"):
    return {"value": value, "sensitivity": sens, "provenance": {"source_type": src, "recorded_on": on}}


def base():
    return {
        "schema_version": "1.0", "candidate_id": "synth-cand-01", "profile_version": 1,
        "updated_on": "2026-11-01", "consent": {"data_storage": True, "recorded_on": "2026-11-01"},
        "fields": {
            "age_18_or_over": fld(True),
            "citizenship": fld("Synthetica", "SENSITIVE"),
            "country_of_residence": fld("Synthetica", "SENSITIVE"),
            "highest_degree_level": fld("BACHELOR"),
            "highest_degree_subject": fld("Civil engineering"),
            "highest_degree_year": fld(2022),
            "highest_degree_grade_as_stated": fld("Second class upper"),
            "target_level": fld("MASTER"),
            "target_field": fld("Water resources"),
            "earliest_start": fld("2027-09"),
            "current_role": fld("Site engineer"),
            "work_experience_months": fld(40),
            "funding_need": fld("FULL", "SENSITIVE"),
            "return_obligation_ok": fld(True),
        },
        "goals": [{"horizon": "LONG", "text": "Lead a public water utility", "recorded_on": "2026-11-01"}],
        "history": [],
    }


def kinds(res):
    return {(f["flag"], f["field"]) for f in res["flags"]}


class Check(unittest.TestCase):
    def test_clean_profile_has_no_flags(self):
        res = P.check(base(), "2026-12-13")
        self.assertEqual(res["flags"], [])
        self.assertEqual(res["blocking"], [])

    def test_forbidden_field_name_blocks(self):
        p = base()
        p["fields"]["passport_expiry"] = fld("2030-01-01", "SENSITIVE")
        res = P.check(p, "2026-12-13")
        self.assertIn(("FORBIDDEN", "passport_expiry"), kinds(res))
        self.assertEqual(res["blocking"], ["FORBIDDEN"])

    def test_forbidden_name_is_case_and_separator_blind(self):
        p = base()
        p["fields"]["National-ID"] = fld("x", "SENSITIVE")
        self.assertIn(("FORBIDDEN", "National-ID"), kinds(P.check(p, "2026-12-13")))

    def test_id_like_value_blocks_even_with_spaces_and_dashes(self):
        p = base()
        p["fields"]["current_role"] = fld("Engineer, staff no 123 456-789")
        self.assertIn(("FORBIDDEN", "current_role"), kinds(P.check(p, "2026-12-13")))
        p["fields"]["current_role"] = fld(1234567890)
        self.assertIn(("FORBIDDEN", "current_role"), kinds(P.check(p, "2026-12-13")))

    def test_dates_and_years_are_not_id_like(self):
        p = base()
        p["fields"]["english_test_date"] = fld("2026-05-30")
        p["fields"]["previous_awards_held"] = fld("Synthetic Prize 2019-2020")
        self.assertNotIn("FORBIDDEN", {f["flag"] for f in P.check(p, "2026-12-13")["flags"]})

    def test_contact_details_warn_but_do_not_block(self):
        p = base()
        p["fields"]["email"] = fld("someone@example.invalid", "SENSITIVE")
        res = P.check(p, "2026-12-13")
        self.assertIn(("NOT_NEEDED", "email"), kinds(res))
        self.assertEqual(res["blocking"], [])

    def test_no_consent_blocks(self):
        p = base()
        p["consent"]["data_storage"] = False
        res = P.check(p, "2026-12-13")
        self.assertIn("NO_CONSENT", res["blocking"])

    def test_sensitivity_lower_than_catalogue(self):
        p = base()
        p["fields"]["citizenship"]["sensitivity"] = "NORMAL"
        self.assertIn(("SENSITIVITY_LOW", "citizenship"), kinds(P.check(p, "2026-12-13")))

    def test_special_category_always_flagged(self):
        p = base()
        p["fields"]["disability_or_adjustments"] = fld("asked for extra time", "SPECIAL_CATEGORY")
        self.assertIn(("SPECIAL_CATEGORY", "disability_or_adjustments"), kinds(P.check(p, "2026-12-13")))

    def test_sfi_inferred_flagged(self):
        p = base()
        p["fields"]["target_field"] = fld("Hydrology", src="SFI_INFERRED")
        self.assertIn(("SFI_INFERRED", "target_field"), kinds(P.check(p, "2026-12-13")))

    def test_stale_only_for_time_sensitive_fields(self):
        p = base()
        p["fields"]["current_role"] = fld("Site engineer", on="2025-12-12")
        p["fields"]["highest_degree_subject"] = fld("Civil engineering", on="2020-01-01")
        k = kinds(P.check(p, "2026-12-13"))
        self.assertIn(("STALE", "current_role"), k)
        self.assertNotIn(("STALE", "highest_degree_subject"), k)
        # exactly 365 days old is not stale yet
        p["fields"]["current_role"] = fld("Site engineer", on="2025-12-13")
        self.assertNotIn(("STALE", "current_role"), kinds(P.check(p, "2026-12-13")))

    def test_minor_flagged_not_blocking(self):
        p = base()
        p["fields"]["age_18_or_over"] = fld(False)
        res = P.check(p, "2026-12-13")
        self.assertIn(("MINOR", "age_18_or_over"), kinds(res))
        self.assertEqual(res["blocking"], [])

    def test_missing_core_listed_with_question(self):
        p = base()
        del p["fields"]["funding_need"]
        res = P.check(p, "2026-12-13")
        miss = [f for f in res["flags"] if f["flag"] == "MISSING_CORE"]
        self.assertEqual([f["field"] for f in miss], ["funding_need"])
        self.assertIn("Ask:", miss[0]["detail"])
        self.assertEqual(res["blocking"], [])

    def test_invalid_profile_is_refused(self):
        p = base()
        p["fields"]["citizenship"]["sensitivity"] = "SECRET"
        with self.assertRaises(ValueError):
            P.check(p, "2026-12-13")
        with self.assertRaises(ValueError):
            P.check(base(), "13/12/2026")


class AdvM06(unittest.TestCase):
    """ADV-M06-02 and -05: identity numbers and special-category fields by name."""

    def test_identity_names_are_forbidden(self):
        for name in ("nationalId", "ni_number", "student_id", "tax_code", "brp", "visa_number"):
            p = base()
            p["fields"][name] = fld("x", "SENSITIVE")
            self.assertIn(("FORBIDDEN", name), kinds(P.check(p, "2026-12-13")), name)

    def test_identity_values_are_forbidden(self):
        for v in ("AB1234567", "QQ 12 34 56 C", "123.456.789", "12/345/6789", "123 456 789"):
            p = base()
            p["fields"]["note"] = fld(v)
            self.assertIn(("FORBIDDEN", "note"), kinds(P.check(p, "2026-12-13")), v)

    def test_years_and_short_numbers_are_not_flagged(self):
        for v in ("2019-2020-2021", "Worked 2018 to 2022", "Room 12345", 40, True):
            p = base()
            p["fields"]["note"] = fld(v)
            self.assertNotIn(("FORBIDDEN", "note"), kinds(P.check(p, "2026-12-13")), v)

    def test_special_category_by_name(self):
        p = base()
        p["fields"]["health_condition"] = fld("synthetic", "NORMAL")
        self.assertIn(("SENSITIVITY_LOW", "health_condition"), kinds(P.check(p, "2026-12-13")))

    def test_lowered_sensitivity_needs_reason_and_confirmation(self):
        n = copy.deepcopy(base())
        n["profile_version"], n["updated_on"] = 2, "2026-12-13"
        n["fields"]["funding_need"]["sensitivity"] = "NORMAL"
        res = P.diff(base(), n)
        self.assertTrue(any("sensitivity lowered" in x for x in res["problems"]))
        self.assertEqual([c["field"] for c in res["confirm_with_candidate"]], ["funding_need"])
        n["history"].append({"field": "funding_need", "old_value": "FULL", "changed_on": "2026-12-13", "reason": "Candidate asked"})
        # M07 CC-134 (RR7-01): a reason no longer makes a level below the catalogue's acceptable
        self.assertEqual(P.diff(base(), n)["problems"],
                         ["funding_need: stored as NORMAL; the catalogue says at least SENSITIVE"])
        m = copy.deepcopy(base())
        m["profile_version"], m["updated_on"] = 2, "2026-12-13"
        m["fields"]["current_role"]["sensitivity"] = "SENSITIVE"  # raising needs no reason
        self.assertEqual(P.diff(base(), m)["problems"], [])


class Diff(unittest.TestCase):
    def new(self):
        n = copy.deepcopy(base())
        n["profile_version"] = 2
        n["updated_on"] = "2026-12-13"
        return n

    def test_change_needs_history_entry(self):
        n = self.new()
        n["fields"]["current_role"] = fld("Project engineer", on="2026-12-13")
        res = P.diff(base(), n)
        self.assertEqual([c["field"] for c in res["confirm_with_candidate"]], ["current_role"])
        self.assertTrue(any("current_role" in p for p in res["problems"]))
        n["history"].append({"field": "current_role", "old_value": "Site engineer",
                             "changed_on": "2026-12-13", "reason": "Promoted"})
        self.assertEqual(P.diff(base(), n)["problems"], [])

    def test_history_with_wrong_old_value_or_date_is_rejected(self):
        n = self.new()
        n["fields"]["current_role"] = fld("Project engineer")
        n["history"].append({"field": "current_role", "old_value": "Intern",
                             "changed_on": "2026-12-13", "reason": "Promoted"})
        self.assertTrue(P.diff(base(), n)["problems"])
        n["history"][0].update(old_value="Site engineer", changed_on="2026-12-01")
        self.assertTrue(P.diff(base(), n)["problems"])

    def test_removal_needs_history_and_is_confirmed(self):
        n = self.new()
        del n["fields"]["return_obligation_ok"]
        res = P.diff(base(), n)
        self.assertEqual(res["confirm_with_candidate"][0]["change"], "REMOVED")
        self.assertTrue(res["problems"])

    def test_added_field_needs_no_history(self):
        n = self.new()
        n["fields"]["english_test_name"] = fld("Synthetic English Test")
        res = P.diff(base(), n)
        self.assertEqual(res["problems"], [])
        self.assertEqual(res["changes"][0]["change"], "ADDED")
        self.assertEqual(res["confirm_with_candidate"], [])

    def test_version_must_step_by_one_and_id_must_match(self):
        n = self.new()
        n["profile_version"] = 3
        self.assertTrue(any("profile_version" in p for p in P.diff(base(), n)["problems"]))
        n = self.new()
        n["candidate_id"] = "synth-cand-02"
        self.assertTrue(any("candidate_id" in p for p in P.diff(base(), n)["problems"]))

    def test_value_type_change_counts(self):
        n = self.new()
        n["fields"]["highest_degree_year"] = fld("2022")
        res = P.diff(base(), n)
        self.assertEqual(res["changes"][0]["change"], "CHANGED")
        n["fields"]["highest_degree_year"] = fld(2022)
        n["fields"]["return_obligation_ok"] = fld(1)
        res = P.diff(base(), n)
        self.assertEqual([c["field"] for c in res["changes"]], ["return_obligation_ok"])
        n["history"].append({"field": "return_obligation_ok", "old_value": 1, "changed_on": "2026-12-13",
                             "reason": "x"})
        self.assertTrue(P.diff(base(), n)["problems"], "history old_value 1 must not match True")


class Cli(unittest.TestCase):
    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = P.main(argv)
        return code, out.getvalue()

    def write(self, d, obj):
        path = os.path.join(d, f"p{len(os.listdir(d))}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            ok = self.write(d, base())
            self.assertEqual(self.run_cli(["check", "--file", ok, "--today", "2026-12-13"])[0], 0)
            p = base()
            p["fields"]["bank_account"] = fld("x", "SENSITIVE")
            bad = self.write(d, p)
            self.assertEqual(self.run_cli(["check", "--file", bad, "--today", "2026-12-13"])[0], 1)
            self.assertEqual(self.run_cli(["check", "--file", os.path.join(d, "none.json"),
                                           "--today", "2026-12-13"])[0], 2)
            nan = os.path.join(d, "nan.json")
            with open(nan, "w") as f:
                f.write(json.dumps(base()).replace('"value": 40', '"value": NaN'))
            self.assertEqual(self.run_cli(["check", "--file", nan, "--today", "2026-12-13"])[0], 2)
            n = copy.deepcopy(base())
            n["profile_version"] = 2
            self.assertEqual(self.run_cli(["diff", "--old", ok, "--new", self.write(d, n)])[0], 0)
            self.assertEqual(self.run_cli(["diff", "--old", ok, "--new", ok])[0], 1)

    def test_catalogue_core_first_and_all(self):
        code, out = self.run_cli(["catalogue", "--format", "json"])
        rows = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(all(r["core"] for r in rows))
        self.assertEqual(len(rows), 14)
        allrows = json.loads(self.run_cli(["catalogue", "--all", "--format", "json"])[1])
        self.assertEqual(len(allrows), 22)

    def test_readback_marks_inferred_and_shows_goals(self):
        p = base()
        p["fields"]["target_field"] = fld("Hydrology", src="SFI_INFERRED")
        text = P.readback(p)
        self.assertIn("SFI inferred this", text)
        self.assertIn("Lead a public water utility", text)
        self.assertIn("Nothing is stored until you say it is right", text)


class Catalogue(unittest.TestCase):
    def test_catalogue_shape(self):
        cat = P.catalogue()
        names = [f["name"] for f in cat["fields"]]
        self.assertEqual(len(names), len(set(names)))
        for f in cat["fields"]:
            self.assertEqual(set(f), {"name", "core", "sensitivity", "ask", "why", "time_sensitive"}, f["name"])
            self.assertIn(f["sensitivity"], P.RANK)
            # no catalogue field may itself trip the forbidden-name rule
            self.assertFalse(any(w in P._key(f["name"]) for w in cat["never_store"]), f["name"])


if __name__ == "__main__":
    unittest.main()
