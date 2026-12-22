"""M12: wording fixes for the problems seen in slice P8 (SP12-01 to SP12-13). Synthetic data only.
These are string checks: they show the words are there, not that a model follows them."""
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class P8Wording(unittest.TestCase):
    def test_c4_action_list_and_direction(self):
        t = text("references/pack-c4-criteria.md")
        for s in ("Use only these action names", "the page's own words", "Translation has a direction",
                  "in `notes`", "the direction it names"):
            self.assertIn(s, t)

    def test_c6_rules(self):
        t = text("references/pack-c6-evidence.md")
        for s in ("list every horizon not given in the Gaps line", "stays SPECIAL_CATEGORY",
                  "the same fact given again keeps its old level", "the candidate must delete it themselves",
                  "show the candidate the whole new profile", "History keeps the old sensitivity",
                  "need not add up to the joined total"):
            self.assertIn(s, t)

    def test_skill_md_rules(self):
        t = text("SKILL.md")
        self.assertIn("`init` follows the yes to the consent question, in a later turn", t)
        self.assertIn("SFI sends no email and cannot; never offer to email or to schedule anything", t)

    def test_c2_watchlist_place_and_stale_page(self):
        t = text("references/pack-c2-opportunities.md")
        self.assertIn("never in `work/`", t)
        self.assertIn("G3 gives BLOCKED", t)

    def test_log_scope(self):
        self.assertIn("question you merely answered", text("references/rules-ai-use.md"))


import copy  # noqa: E402
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_dates as D  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_profile as P  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402


class G14Notes(unittest.TestCase):  # RV12-01, RV12-02
    def gate(self, note, doc):
        p = base()
        p["fields"]["health_condition"] = fld(True, "SPECIAL_CATEGORY")
        p["fields"]["health_condition"]["note"] = note
        return G.g14({"profile": p, "documents": [{"document_id": "d1", "text": doc}]})["status"]

    def test_a_short_note_does_not_block_documents(self):
        for note in ("yes", "confirmed", "since 2019", "mild"):
            self.assertEqual(self.gate(note, "I confirmed the venue since 2019, yes, and it was mild."), "PASS", note)

    def test_full_stop_two_sentences_and_line_break_are_matched(self):
        self.assertEqual(self.gate("Type 1 diabetes, diagnosed at 14.", "I have type 1 diabetes, diagnosed at 14, and sail."), "FAIL")
        self.assertEqual(self.gate("Needs insulin daily. Diagnosed at fourteen years old.", "He was diagnosed at fourteen years old."), "FAIL")
        self.assertEqual(self.gate("Type 1 diabetes diagnosed at 14", "I have type 1 diabetes\ndiagnosed at 14."), "FAIL")


class NamesAndNotes(unittest.TestCase):  # RV12-03, 04, 06
    def test_ordinary_names_are_not_special(self):
        for k in ("medical_school_name", "medical_degree_university", "political_science_degree_grade",
                  "health_policy_job_title", "criminal_law_internship_employer", "medical_training_hospital"):
            self.assertFalse(P._special_name(k), k)

    def test_bare_identity_names_are_special(self):
        for k in ("religious_school", "faith_school", "refugee_camp", "refugee_programme", "disability_programme"):
            self.assertTrue(P._special_name(k), k)
        self.assertFalse(P._special_name("refugee_camp_volunteering"))

    def test_more_note_words_are_flagged(self):
        for note in ("health reasons", "medical leave", "PTSD after the war", "had a stroke in 2022"):
            p = base()
            p["fields"]["current_role"] = fld("Engineer", "NORMAL")
            p["fields"]["current_role"]["note"] = note
            self.assertTrue([f for f in P.check(p, "2026-12-18")["flags"] if f["flag"] == "SENSITIVITY_LOW"], note)


class IdForms(unittest.TestCase):  # RV12-07 to RV12-11
    def test_grant_agreement_only_with_the_eu_prefix(self):
        self.assertFalse(P._id_value("ERC grant agreement No 101012345"))
        self.assertTrue(P._id_value("grant agreement no. 123456789"))

    def test_orcid_label_words_only(self):
        self.assertFalse(P._id_value("ORCID: 0000-0002-1825-0097"))
        self.assertFalse(P._id_value("ORCID 0000 0002 1825 0097"))
        self.assertTrue(P._id_value("ORCID: none yet. Card 0000-0002-1825-0097"))

    def test_bare_orcid_in_an_orcid_field(self):
        p = base()
        p["fields"]["orcid"] = fld("0000-0002-1825-0097", "NORMAL")
        self.assertFalse([f for f in P.check(p, "2026-12-18")["flags"] if f["flag"] == "FORBIDDEN" and f["field"] == "orcid"])

    def test_unicode_dashes_in_numbers(self):
        self.assertTrue(P._id_value("passport 123\u2013456\u2013789"))
        self.assertTrue(P._id_value("1234\u20105678\u20109012"))
        self.assertFalse(P._id_value("BSc 2019\u20132023"))

    def test_arxiv_ids_are_not_id_numbers(self):
        self.assertFalse(P._id_value("see arXiv:2301.12345"))


class MoreLinks(unittest.TestCase):  # RV12-12
    def test_cyrillic_and_thai_after_a_closing_quote(self):
        for t in ("\u0421\u0430\u0439\u0442 \u2018https://example.org/page\u2019\u0441\u043e\u043e\u0431\u0449\u0430\u0435\u0442",
                  "\u2018https://example.org/page\u2019\u0e23\u0e30\u0e1a\u0e38"):
            self.assertEqual(sorted(k for _, k in C.keys(t)), ["https://example.org/page"])


class DateEnds(unittest.TestCase):  # RV12-13
    def test_days_left_at_the_calendar_ends_is_a_plain_error(self):
        for args in (["days-left", "--deadline", "0001-01-01", "--tz-ambiguous", "--today", "2026-12-18"],
                     ["days-left", "--deadline", "9999-12-31", "--time", "23:59", "--tz", "America/New_York", "--today", "2026-12-18"]):
            try:
                rc = D.main(args)
            except OverflowError:
                self.fail("traceback")
            self.assertIn(rc, (0, 2))


class WordingM12b(unittest.TestCase):  # RV12-06, 14, 15
    def test_texts(self):
        self.assertIn("one folder called `work/`", text("SKILL.md"))
        self.assertIn("write no file that holds their personal data", text("SKILL.md"))  # M13 RV13-09
        self.assertIn("do not rename the job or other field", text("references/pack-c6-evidence.md"))
        self.assertNotIn("and bars or limits others", text("references/pack-c4-criteria.md"))
        self.assertNotIn("and bars or limits others", text("references/rules-ai-use.md"))


class AfterP9(unittest.TestCase):  # CC-222 (P9 findings)
    def test_note_keeps_the_candidates_words(self):
        self.assertIn("in their own words (keep \"my\" and \"I\"", text("references/pack-c6-evidence.md"))

    def test_an_ended_role_stays_a_field_with_until(self):
        self.assertIn("keep the old one as its own field with `until`", text("references/pack-c6-evidence.md"))


class OpenP9Wording(unittest.TestCase):  # CC-223 (P9 open problems, wording only)
    def test_wording_present(self):
        for path, frag in [
            ("SKILL.md", "exits 1 when it flags planted instructions"),
            ("SKILL.md", "follow pack C2 section 8c"),
            ("references/pack-c2-opportunities.md", "never in `work/`"),
            ("references/pack-c2-opportunities.md", "record the words, do not treat them as a fact"),
            ("references/pack-c6-evidence.md", "Ask once; after that use the stored value"),
            ("references/rules-ai-use.md", "For a translation, say the direction"),
            ("scripts/sfi_profile.py", "chooses to keep it (a programme rule may need it)"),
        ]:
            self.assertIn(frag, text(path))


if __name__ == "__main__":
    unittest.main()
