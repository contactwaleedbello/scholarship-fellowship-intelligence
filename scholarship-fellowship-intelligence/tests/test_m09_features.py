"""M09: script features from slice P5 (SK-9 organisation authors, SK-10 month count, SK-11 folder-missing line)."""
import io
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import time
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_dates as D  # noqa: E402
import sfi_store as S  # noqa: E402


class OrganisationAuthors(unittest.TestCase):
    def who(self, text):
        return [k for kind, k, _ in C.find(text) if kind == "AUTHOR_YEAR"]

    def test_organisation_in_brackets(self):
        self.assertEqual(self.who("Rising seas (Harbour Authority, 2026) matter."), ["Harbour Authority 2026"])

    def test_joining_words_and_three_words(self):
        self.assertEqual(self.who("(Department for Transport, 2021)"), ["Department for Transport 2021"])
        self.assertEqual(self.who("(World Health Organization, 2020)"), ["World Health Organization 2020"])

    def test_person_forms_unchanged(self):
        self.assertEqual(self.who("(Okafor et al., 2020) and (Okafor and Adeyemi, 2019) and Okafor (2021)"),
                         ["Okafor et al. 2020", "Okafor and Adeyemi 2019", "Okafor 2021"])

    def test_sentence_starters_and_months_are_not_organisations(self):
        self.assertEqual(self.who("(In March, 2021) (Figure Two, 2020) (Section Three, 2020)"), [])

    def test_no_slow_input(self):
        t = time.time()
        C.find("(" + "Aa " * 5000 + ", 2020)")
        C.find("(" + "Aa of " * 3000 + "2020)")
        self.assertLess(time.time() - t, 2)


class MonthCount(unittest.TestCase):
    def test_between(self):
        r = D.months_between("2025-03", "2027-11")
        self.assertEqual((r["completed_months"], r["calendar_months_inclusive"]), (33, 33))  # M10 (RV10-03): both end dates count, so Mar 2025 to Nov 2027 is 33 months

    def test_day_of_month_rule(self):
        self.assertEqual(D.months_between("2025-03-15", "2025-04-13")["completed_months"], 0)
        self.assertEqual(D.months_between("2025-03-15", "2025-04-14")["completed_months"], 1)

    def test_total_sums_and_sorts(self):
        r = D.months_total(["2025-03:2027-11", "2022-06:2022-09"])
        self.assertEqual(r["total_completed_months"], 37)
        self.assertEqual(r["ranges"][0]["from"], "2022-06-01")

    def test_overlap_is_refused(self):
        with self.assertRaises(ValueError):
            D.months_total(["2022-06:2022-09", "2022-08:2022-12"])

    def test_touching_ranges_are_allowed(self):
        self.assertEqual(D.months_total(["2022-06:2022-09", "2022-10:2022-12"])["total_completed_months"], 7)
        with self.assertRaises(ValueError):  # a month given twice is an overlap now that a month end is its last day
            D.months_total(["2022-06:2022-09", "2022-09:2022-12"])

    def test_bad_input(self):
        for a, b in (("2027-11", "2025-01"), ("2025-13", "2026-01"), ("2025", "2026-01"), ("2025-02-30", "2026-01")):
            with self.assertRaises(ValueError):
                D.months_between(a, b)
        with self.assertRaises(ValueError):
            D.months_total(["2022-06"])

    def test_command_line_exit_codes(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(D.main(["months-between", "--from", "2025-03", "--to", "2025-05"]), 0)
            self.assertEqual(D.main(["months-total", "--range", "2025-03:2025-05"]), 0)
        self.assertEqual(D.main(["months-between", "--from", "2025-05", "--to", "2025-03"]), 2)


class MonthTotalsJoined(unittest.TestCase):
    """CC-189: P6 showed that adjacent ranges lose a part month and that no inclusive total was given."""

    def test_adjacent_ranges_are_joined(self):
        r = D.months_total(["2023-01-20:2023-02-10", "2023-02-11:2023-03-05"])
        self.assertEqual(r["total_completed_months"], 0)
        self.assertEqual(r["total_completed_months_joined"], 1)

    def test_gap_is_not_joined(self):
        r = D.months_total(["2020-01:2020-06", "2020-09:2020-12"])
        self.assertEqual(r["total_completed_months_joined"], r["total_completed_months"])

    def test_inclusive_counts_each_month_once(self):
        r = D.months_total(["2022-01:2022-03-30", "2022-03-31:2022-05"])
        self.assertEqual(r["total_calendar_months_inclusive"], 5)
        r = D.months_total(["2019-03:2022-12", "2023-01:2028-04-12"])
        self.assertEqual(r["total_calendar_months_inclusive"], 110)

    def test_full_year_and_month_form_are_whole_months(self):
        # RV10-03: 1 Jan to 31 Dec is 12; Jan-Jun plus Jul-Dec given as months is 12; the P6 shape equals one range
        self.assertEqual(D.months_between("2023-01-01", "2023-12-31")["completed_months"], 12)
        self.assertEqual(D.months_total(["2023-01:2023-06", "2023-07:2023-12"])["total_completed_months_joined"], 12)
        a = D.months_total(["2019-03:2022-12", "2023-01:2028-04-12"])["total_completed_months_joined"]
        self.assertEqual(a, D.months_between("2019-03", "2028-04-12")["completed_months"])

    def test_same_day_twice_is_an_overlap(self):
        with self.assertRaises(ValueError):
            D.months_total(["2023-01-01:2023-01-01", "2023-01-01:2023-01-01"])

    def test_overlap_still_refused(self):
        with self.assertRaises(ValueError):
            D.months_total(["2020-01:2020-06", "2020-04:2020-12"])


class SliceP6Wording(unittest.TestCase):
    """CC-190: the P6 run showed gaps in the written rules. These tests keep the new wording in place."""

    def read(self, rel):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, rel), encoding="utf-8") as f:
            return f.read()

    def test_banned_test_is_written(self):
        self.assertIn("How to tell BANNED from RESTRICTED", self.read("references/pack-c4-criteria.md"))

    def test_remove_one_value_path_is_written(self):
        self.assertIn("Remove one value completely", self.read("references/pack-c6-evidence.md"))

    def test_month_total_names_new_fields(self):
        t = self.read("references/pack-c6-evidence.md")
        self.assertIn("total_completed_months_joined", t)

    def test_no_id_digits_in_commands(self):
        self.assertIn("Never type any part of an ID number", self.read("references/pack-c6-evidence.md"))

    def test_skill_rules(self):
        t = self.read("SKILL.md")
        self.assertIn("only what they told you", t)
        self.assertIn("ask before writing them too", t)


class FolderMissingLine(unittest.TestCase):
    def run_check(self, root):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = S.main(["check", "--root", root])
        return rc, out.getvalue()

    def test_missing_folder_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, text = self.run_check(os.path.join(tmp, "sfi-data-new"))
        self.assertEqual(rc, 0)
        self.assertIn("may hold SFI data", text)
        self.assertIn("does not exist yet", text)
        self.assertIn("consent", text)

    def test_existing_folder_has_no_such_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, text = self.run_check(tmp)
        self.assertEqual(rc, 0)
        self.assertNotIn("does not exist", text)


class ReviewRemediation(unittest.TestCase):
    """M09: fixes for the independent review of the M08 fixes (RV9-01 to RV9-17)."""

    def test_engine_version_and_skill_version(self):
        import sfi_gates as G
        import sfi_validate as V
        self.assertEqual(G.ENGINE_VERSION, "sfi_gates 1.14.0")
        self.assertIn(G.ENGINE_VERSION, V.READY_ENGINES)
        skill = open(os.path.join(HERE, "..", "SKILL.md"), encoding="utf-8").read()
        self.assertIn("Version: 0.15.0 (M15).", skill)

    def test_rv9_01_stray_quote_never_hides_a_note(self):
        import sfi_gates as G
        for t in ('I use a 13" laptop for field notes. [Methods not written yet] My mentor called it "bold".',
                  'Section 2: "Impact [to be written] -- my supervisor said "excellent" work.'):
            self.assertEqual(len(G.placeholders(t)), 1, t)

    def test_rv9_01_note_in_a_quotation_is_held_for_review(self):
        import sfi_gates as G
        doc = {"documents": [{"document_id": "D1", "text": 'She wrote "the [to be added] clause" in the margin.'}]}
        self.assertEqual(G.g16(doc)["status"], "HOLD")
        doc = {"documents": [{"document_id": "D1", "text": "Plain text."}]}
        self.assertEqual(G.g16(doc)["status"], "PASS")

    def test_rv9_06_other_apostrophes(self):
        import sfi_gates as G
        for ap in ("\u02bc", "`", "\u00b4"):
            self.assertTrue(G.placeholders(f"[I haven{ap}t written this yet]"), ap)

    def test_rv9_10_quotation_with_full_stop(self):
        import sfi_gates as G
        self.assertTrue(G.placeholders('Personal statement: "[Not written yet]."'))

    def test_rv9_11_many_quoted_notes_are_fast(self):
        import sfi_gates as G
        t0 = time.time()
        G.placeholders('"x [to be added] y" ' * 8000)
        self.assertLess(time.time() - t0, 2)

    def _g13(self, state, permitted):
        import copy
        if HERE not in sys.path:
            sys.path.insert(0, HERE)  # the install test runs each file alone
        from test_m05_gates import bundle, gate
        b = bundle()
        b["ai_use_policy"] = {"schema_version": "1.0", "opportunity_id": b["opportunity"]["opportunity_id"],
                              "cycle": b["opportunity"]["cycle"], "state": state, "policy_quote": "q",
                              "source_id": "SRC-SYN-01", "checked_on": "2026-12-01", "disclosure_required": True,
                              "actions": [{"action": "NO_APPLICATION_TEXT", "permitted": permitted, "quote": "q"}]
                              if permitted else []}
        e = copy.deepcopy(b["assistance_log"][0])
        e.update(entry_id="e-1", mode="MINIMUM", policy_action="NO_APPLICATION_TEXT", action="Checked a deadline")
        b["assistance_log"] = [e]
        return gate(b, "G13")["status"]

    def test_rv9_12_unclear_no_application_text_gives_hold(self):
        self.assertEqual(self._g13("CHECKED_RESTRICTED", "UNCLEAR"), "HOLD")
        self.assertEqual(self._g13("CHECKED_RESTRICTED", "NO"), "FAIL")
        self.assertEqual(self._g13("CHECKED_RESTRICTED", "YES"), "PASS")

    def test_rv9_02_ids_are_not_hidden_by_the_strip(self):
        import sfi_profile as P
        for v in ("Card 4111-1111-1111-1111", "Passport no. 1234-5678-9012-3456", "Paid GBP 100, 123 456 789 is my student number",
                  "Student number 123456789, 500 GBP fee", "neither the old card nor 123456789"):
            self.assertTrue(P._id_value(v), v)
        for v in ("ORCID 0000-0002-1825-0097", "Award GBP 250,000 over 3 years", "EPSRC grant EP/T012345/1"):
            self.assertFalse(P._id_value(v), v)

    def test_rv9_03_id_check_is_fast(self):
        import sfi_profile as P
        t0 = time.time()
        P._id_value("1 " * 8000)
        P._id_value("1 1 a" * 4000)
        self.assertLess(time.time() - t0, 2)

    def test_rv9_04_failed_state_write_keeps_the_old_state(self):
        import json
        import resource
        import signal
        import sfi_fetch as F
        d = tempfile.mkdtemp()
        sp = os.path.join(d, "state.json")
        old = {"example.org": {"t": 1000.0, "gap": 30.0}, "a.example": {"t": 1001.0, "gap": 60.0}}
        with open(sp, "w") as f:
            json.dump(old, f)
        size = os.path.getsize(sp)
        prev = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, resource.RLIM_INFINITY))
        try:
            with self.assertRaises(F.Stop) as cm:
                F._waiter(sp, sleep=lambda s: None, now=lambda: 5000.0)("new-host.example", 30.0)
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
            signal.signal(signal.SIGXFSZ, prev)
        self.assertEqual(cm.exception.status, "BAD_STATE")
        with open(sp) as f:
            self.assertEqual(json.load(f), old)

    def test_rv9_05_and_17_candidate_data_check(self):
        import check_no_candidate_data as K
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "outside")
            os.mkdir(data)
            sk = os.path.join(tmp, "skill")
            os.makedirs(os.path.join(sk, "scripts"))
            os.symlink(data, os.path.join(sk, "scripts", "__pycache__"))
            self.assertTrue(K.scan(sk))
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "scripts", "__pycache__"))
            with open(os.path.join(tmp, "scripts", "__pycache__", "x.pyc"), "wb") as f:
                f.write(b"")
            self.assertEqual(K.scan(tmp), [])  # a real cache folder with only .pyc files stays allowed
            with open(os.path.join(tmp, "scripts", "__pycache__", "notes.txt"), "w") as f:
                f.write("x")
            self.assertTrue(K.scan(tmp))
        with tempfile.TemporaryDirectory() as tmp:
            os.mkfifo(os.path.join(tmp, "pipe"))
            self.assertTrue(K.scan(tmp))  # reported, and it did not hang

    def test_rv9_07_08_dates(self):
        import sfi_validate as V
        self.assertIsNone(V._partial("2027-00"))
        self.assertIsNone(V._partial("2021-03-00"))
        self.assertTrue(V._partial("2020-05"))
        self.assertFalse(V._later((2020, 5, 0), (2020, 0, 0)))
        self.assertFalse(V._later((2020, 5, 10), (2020, 5, 0)))
        self.assertTrue(V._later((2021, 1, 0), (2020, 12, 0)))
        self.assertTrue(V._later((2020, 6, 1), (2020, 5, 30)))

    def test_rv9_09_special_names(self):
        import sfi_profile as P
        for n in ("disabled_student", "disability_student_grant", "refugee_student", "medical_career_break",
                  "disability_insurance_claim", "lgbt_student_network"):
            self.assertTrue(P._special_name(n), n)
        for n in ("medical_degree", "criminal_law_internship"):
            self.assertFalse(P._special_name(n), n)

    def test_rv9_09_personal_later_words_keep_the_flag(self):
        # Mutation run 2: the first test used names that were flagged anyway. These need the personal-later words.
        import sfi_profile as P
        for n in ("medical_degree_allowance", "medical_degree_grant", "medical_degree_break", "medical_degree_absence",
                  "criminal_law_exemption", "medical_school_claim", "medical_law_network", "medical_degree_group"):
            self.assertTrue(P._special_name(n), n)

    def test_rv9_02_currency_code_must_be_capitals(self):
        import sfi_profile as P
        self.assertTrue(P._id_value("cad 123.456.789"))
        self.assertFalse(P._id_value("GBP 250,000"))

    def test_rv9_15_closing_curly_quote_cut_at_link_end(self):
        # Mutation run 2: "smart quote kept at link end" was labelled equivalent, but CC-186 made it real.
        for q in ("\u2019", "\u201d"):
            self.assertEqual([k for _, k, _ in C.find("see https://a.example.org/x" + q + " end")],
                             ["https://a.example.org/x"], q)

    def test_rv9_15_possessive_after_a_link_only(self):
        self.assertEqual([k for _, k, _ in C.find("https://a.example.org/it\u2019s-here")], ["https://a.example.org/it\u2019s-here"])
        self.assertEqual([k for _, k, _ in C.find("see https://a.example.org/x\u2019s page")], ["https://a.example.org/x"])


if __name__ == "__main__":
    unittest.main()
