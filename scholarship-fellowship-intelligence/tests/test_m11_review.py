"""M11: fixes for the independent review of the M10 fixes (RV11-01 to RV11-15). Synthetic data only.
Each test names the finding. The reviewer's reproduction scripts are in M11/eval/rereview/repro/."""
import copy
import os
import subprocess
import sys
import tempfile
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_dates as D  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_profile as P  # noqa: E402
import sfi_store as S  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402


def text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class DatesTop(unittest.TestCase):  # RV11-01
    def test_last_day_of_9999_is_a_plain_error(self):
        for a, b in (("2020-01", "9999-12-31"),):
            with self.assertRaisesRegex(ValueError, "outside the dates"):
                D.months_between(a, b)
        with self.assertRaisesRegex(ValueError, "outside the dates"):
            D.months_total(["9999-01:9999-12-31"])


class NoteReachesTheGates(unittest.TestCase):  # RV11-02
    def prof(self):
        p = base()
        p["fields"]["health_condition"] = fld(True, "SPECIAL_CATEGORY")
        p["fields"]["health_condition"]["note"] = "Type 1 diabetes, diagnosed at 14"
        return p

    def test_g14_reads_the_note_of_a_special_field(self):
        b = {"profile": self.prof(), "documents": [{"document_id": "d1", "text": "I have Type 1 diabetes, diagnosed at 14, and still sailed."}]}
        self.assertEqual(G.g14(b)["status"], "FAIL")

    def test_g14_still_passes_a_clean_document(self):
        b = {"profile": self.prof(), "documents": [{"document_id": "d1", "text": "I led a water team."}]}
        self.assertEqual(G.g14(b)["status"], "PASS")

    def test_check_flags_a_health_fact_in_a_note_on_a_normal_field(self):
        p = base()
        p["fields"]["current_role"] = fld("Engineer", "NORMAL")
        p["fields"]["current_role"]["note"] = "on sick leave for depression since March"
        r = P.check(p, "2026-12-18")
        self.assertTrue([f for f in r["flags"] if f["flag"] == "SENSITIVITY_LOW" and f["field"] == "current_role"])

    def test_a_plain_funding_note_is_not_flagged(self):
        p = base()
        p["fields"]["funding_need"] = fld("full", "SENSITIVE")
        p["fields"]["funding_need"]["note"] = "my employer pays 30 per cent of fees"
        r = P.check(p, "2026-12-18")
        self.assertFalse([f for f in r["flags"] if f["field"] == "funding_need" and f["flag"] == "SENSITIVITY_LOW"])


class OrcidAndGrants(unittest.TestCase):  # RV11-03, RV11-04
    def test_real_orcid_forms_are_not_ids(self):
        for t in ("My ORCID iD is 0000-0002-1825-0097", "ORCID-iD: 0000-0002-1825-0097",
                  "ORCID identifier 0000-0002-1825-0097", "orcid.org/0000-0002-1825-0097"):
            self.assertFalse(P._id_value(t), t)

    def test_a_card_number_labelled_orcid_is_still_flagged(self):
        for t in ("ORCID is 4111-1111-1111-1111", "ORCID number 5500-0000-0000-0004", "ORCID iD 1234-5678-9012-3456"):
            self.assertTrue(P._id_value(t), t)

    def test_grant_forms(self):
        for t in ("grant reference no. EP/T012345/1", "ERC grant agreement No 101012345", "Horizon Europe grant 101034567"):
            self.assertFalse(P._id_value(t), t)
        self.assertTrue(P._id_value("passport 123456789"))


class SpecialNames(unittest.TestCase):  # RV11-05
    def test_sibling_names_are_flagged(self):
        for k in ("refugee_programme_participant", "disability_course_interruption", "refugee_camp_beneficiary",
                  "medical_training_interruption", "medical_school_withdrawal", "asylum_law_client"):
            self.assertTrue(P._special_name(k), k)

    def test_subject_names_stay_unflagged(self):
        for k in ("medical_degree", "criminal_law_internship", "genetics_research_experience", "refugee_camp_volunteering",
                  "public_health", "disability_studies_research"):
            self.assertFalse(P._special_name(k), k)


class LinkKeys(unittest.TestCase):  # RV11-06
    def keys(self, t):
        return sorted(k for _, k in C.keys(t))

    def test_accent_after_curly_quote_and_dash_in_path_stay(self):
        self.assertEqual(self.keys("Voir https://fr.example.org/wiki/L’Été_indien pour."), ["https://fr.example.org/wiki/L’Été_indien"])
        self.assertEqual(self.keys("See https://a.example.org/1914—1918/archive now."), ["https://a.example.org/1914—1918/archive"])

    def test_the_rv10_cases_still_cut(self):
        self.assertEqual(self.keys("See ‘https://a.example.org/x’—that page."), ["https://a.example.org/x"])
        self.assertEqual(self.keys("x https://a.org/p’文字"), ["https://a.org/p"])


class LockAndStore(unittest.TestCase):  # RV11-07, RV11-08
    def test_store_check_refuses_a_path_under_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "notes.txt")
            open(f, "w").close()
            r = subprocess.run([sys.executable, "-I", "-B", os.path.join(ROOT, "scripts", "sfi_store.py"), "check",
                                "--root", os.path.join(f, "sfi-data")], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("is a file", r.stdout + r.stderr)

    def test_lock_file_is_opened_without_following_a_link(self):
        src = text("scripts/sfi_fetch.py")
        self.assertIn("O_NOFOLLOW", src)


class IdCheckCoverage(unittest.TestCase):  # RV11-13
    def test_check_reads_history_goals_and_source_refs(self):
        p = base()
        p["fields"]["nationality"] = fld("Ruritanian", "SENSITIVE")
        p["fields"]["nationality"]["provenance"]["source_ref"] = "passport AB1234567"
        p["goals"] = [{"horizon": "SHORT", "text": "Renew student ID 12345678", "recorded_on": "2026-12-01"}]
        p["history"] = [{"field": "nationality", "old_value": "Ruritanian, passport no. 123456789",
                         "changed_on": "2026-12-01", "reason": "number removed"}]
        where = sorted(f["field"] for f in P.check(p, "2026-12-18")["flags"] if f["flag"] == "FORBIDDEN")
        self.assertEqual(where, ["goals[0]", "history[0].nationality", "nationality"])


class Wording(unittest.TestCase):  # RV11-09, 10, 11, 12, 15
    def test_delete_text_names_what_really_goes(self):
        t = text("references/pack-c6-evidence.md")
        self.assertIn("Programme and AI-policy records are kept", t)
        self.assertNotIn("and programme records. All of it goes", t)

    def test_restricted_means_clearly_allows_some_use(self):
        # M13 (RV13-14): reworded; a page that only bars some uses is RESTRICTED, one that bars all is BANNED
        self.assertIn("names at least one use of generative AI", text("references/pack-c4-criteria.md"))
        self.assertIn("names at least one use of generative AI", text("references/rules-ai-use.md"))

    def test_rule_9_defines_the_work_folder_and_allows_working_files(self):
        t = text("SKILL.md")
        self.assertIn("one folder called `work/`", t)
        self.assertNotIn("The one write before the yes", t)

    def test_the_chat_is_itself_an_ai_tool(self):
        self.assertIn("This chat is itself a generative AI tool", text("references/rules-ai-use.md"))


class EngineVersion(unittest.TestCase):  # CC-211 (G14 changed)
    def test_engine_is_1_10_0_and_older_reports_still_ready(self):
        import sfi_validate as V
        self.assertIn("sfi_gates 1.10.0", V.READY_ENGINES)
        self.assertEqual(G.ENGINE_VERSION, "sfi_gates 1.14.0")
        self.assertIn("sfi_gates 1.9.0", V.READY_ENGINES)


if __name__ == "__main__":
    unittest.main()
