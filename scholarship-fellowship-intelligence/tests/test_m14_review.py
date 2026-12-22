"""M14: fixes for the RV14 review of the M13 changes. Synthetic data only."""
import os
import sys
sys.dont_write_bytecode = True
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import sfi_gates as G  # noqa: E402
import sfi_profile as P  # noqa: E402
from test_m06_profile import base, fld  # noqa: E402


def text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class G14M14(unittest.TestCase):  # RV14-01 to RV14-05, RV14-09
    def gate(self, note, doc, value=True, name="health_condition"):
        p = base()
        p["fields"][name] = fld(value, "SPECIAL_CATEGORY")
        p["fields"][name]["note"] = note
        return G.g14({"profile": p, "documents": [{"document_id": "d1", "text": doc}]})["status"]

    def test_short_notes_not_on_a_word_list_are_matched(self):  # RV14-01
        for note, doc in (("Asthma", "I live with asthma."), ("Lupus", "I have lupus."), ("Sickle cell", "I have sickle cell."),
                          ("MS", "I have MS and still sail.")):
            self.assertEqual(self.gate(note, doc), "FAIL", note)

    def test_stop_word_and_digit_notes_do_not_block(self):
        for note in ("yes", "confirmed", "since 2019", "mild", "n/a"):
            self.assertEqual(self.gate(note, "I confirmed it, yes, since 2019, n/a, a mild day."), "PASS", note)

    def test_derived_words_and_union_of_are_matched(self):  # RV14-02, 03
        self.assertEqual(self.gate("Converted in 2015. Christianity guides how I volunteer every week.",
                                   "Christianity guides how I volunteer every week, always.", name="religion"), "FAIL")
        self.assertEqual(self.gate("Joined in 2020. Member of the National Union of Teachers.",
                                   "As a Member of the National Union of Teachers, I sat on the pay panel.", name="trade_union_member"), "FAIL")

    def test_a_detail_sentence_with_no_listed_word_is_matched(self):  # RV14-04
        self.assertEqual(self.gate("Type 1 since age nine. I wear an insulin pump at all times.",
                                   "I wear an insulin pump at all times, even on the boat."), "FAIL")

    def test_a_bare_special_word_from_a_comma_piece_does_not_block(self):  # RV14-05
        self.assertEqual(self.gate("Since 2021, union member", "I studied how European Union member states fund research."), "PASS")
        self.assertEqual(self.gate("Christian, attends weekly", "My placement with Christian Aid taught me a lot."), "PASS")
        self.assertEqual(self.gate("Blind, since birth", "I ran a double-blind trial for my MSc."), "PASS")

    def test_a_special_word_in_one_sentence_and_a_common_phrase_in_another(self):  # RV14-09
        self.assertEqual(self.gate("Epilepsy. I was 14.", "When I was 14, I built a raft from old drums."), "PASS")

    def test_a_health_or_medical_word_makes_a_short_sentence_matchable(self):  # pins NOTE_STEMS health and medical
        self.assertEqual(self.gate("Poor health since childhood. I am fine.", "I have had poor health since childhood and I sail."), "FAIL")
        self.assertEqual(self.gate("Medical leave in 2020. I am fine.", "I took medical leave in 2020 and returned."), "FAIL")


class CheckM14(unittest.TestCase):  # RV14-02, 03, 06, 09
    def warns(self, note):
        p = base()
        p["fields"]["hobby"] = fld("sailing", "NORMAL")
        p["fields"]["hobby"]["note"] = note
        return any(f["flag"] == "SENSITIVITY_LOW" for f in P.check(p, "2026-12-01")["flags"])

    def test_derived_words_warn(self):
        for n in ("Christianity guides my volunteering", "my deafness", "a prisoner of conscience", "sickle cell trait", "unions"):
            self.assertTrue(self.warns(n), n)

    def test_union_of_and_church_choir_warn_but_not_across_a_full_stop(self):
        self.assertTrue(self.warns("Member of the National Union of Teachers"))
        self.assertTrue(self.warns("member of church choir"))
        self.assertTrue(self.warns("Medical student. Union member since 2020."))

    def test_ordinary_notes_still_do_not_warn(self):  # pins the RV13-06 fix inside `check` (RV14-09)
        for n in ("Churchill Fellowship 2024", "Temple University", "European Union grant", "my MSc is in Global Health"):
            self.assertFalse(self.warns(n), n)

    def test_study_and_activity_names_are_ordinary(self):  # RV14-06
        for k in ("medical_training_start_date", "medical_sector_job_start_date", "medical_field_start_date",
                  "refugee_camp_volunteering_start_date", "medical_volunteering_end_date", "volunteer_refugee_camp",
                  "managed_disability_programme"):
            self.assertFalse(P._special_name(k), k)

    def test_treatment_names_stay_special(self):
        for k in ("medical_lab_results", "therapy_course_end_date", "former_refugee_camp"):
            self.assertTrue(P._special_name(k), k)


class WordingM14(unittest.TestCase):  # RV14-07, 08, 10, 11 (string checks)
    def test_texts(self):
        for path, frag in [
            ("references/pack-c4-criteria.md", "a second entry would hold every translation"),
            ("references/rules-ai-use.md", "An explanation of a rule is a question answered: log it only when the programme asks"),
            ("references/pack-c2-opportunities.md", "Say what the gate printed"),
            ("SKILL.md", "give no READY label (RV14-11)"),
            ("references/error-handling.md", "give no READY label (RV14-11)"),
            ("SKILL.md", "not even to check that none leaked"),  # CC-237
        ]:
            self.assertIn(frag, text(path))


if __name__ == "__main__":
    unittest.main()
