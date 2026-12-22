"""M15: fixes for the RV15 review of the M14 changes. Synthetic data only."""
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


def c4_text():
    return text("references/pack-c4-criteria.md")


class G14M15(unittest.TestCase):
    def gate(self, note, doc, value=True, name="health_condition"):
        p = base()
        p["fields"][name] = fld(value, "SPECIAL_CATEGORY")
        p["fields"][name]["note"] = note
        return G.g14({"profile": p, "documents": [{"document_id": "d1", "text": doc}]})["status"]

    def test_short_condition_head_is_matched(self):  # RV15-01
        for note, doc in (("HIV positive, diagnosed 2019", "Being HIV positive has shaped my research."),
                          ("Epilepsy, diagnosed 2019", "Living with epilepsy shaped me."),
                          ("Epilepsy. Diagnosed in 2019.", "Epilepsy shaped my studies."),
                          ("Bipolar disorder, since 2018", "I have bipolar disorder."),
                          ("Depression; on sertraline", "My depression taught me resilience."),
                          ("Deaf. Uses BSL interpreters.", "I am Deaf and proud."),
                          ("Muslim, prays daily", "As a Muslim I value service."),
                          ("Prison, 2012 to 2014", "My time in prison changed my path."),
                          ("HIV positive. Diagnosed 2019.", "Being HIV positive changed me."),
                          ("Gay, out since 2015", "I am gay and out at work.")):
            self.assertEqual(self.gate(note, doc, name="health_condition"), "FAIL", note)

    def test_common_words_do_not_block(self):  # RV15-02
        for note, doc in (("Moderate", "I received a moderate grant."), ("Severe", "A severe storm hit the lab."),
                          ("Not applicable", "The fee is not applicable here."), ("Well managed", "A well managed team."),
                          ("Declined", "The loan was declined."), ("Occasionally", "I occasionally teach."),
                          ("Controlled", "A controlled trial."), ("No issues", "There were no issues in the pilot.")):
            self.assertEqual(self.gate(note, doc), "PASS", note)

    def test_phrase_prone_heads_are_not_firm(self):  # CC-242 (mutation survivors)
        self.assertEqual(self.gate("Medical, since 2019 diagnosis review", "I study medical ethics at university."), "PASS")
        self.assertEqual(self.gate("Healthy, no issues noted", "A healthy diet helps."), "PASS")
        self.assertEqual(self.gate("Unions, since 2019 joined", "Many unions met in the hall."), "PASS")
        for note, doc in (("Blindness, since birth", "My blindness shaped me."), ("Hindu, practising", "As a Hindu I fast."),
                          ("Christianity, since 2015", "Christianity guides me.")):
            self.assertEqual(self.gate(note, doc, name="religion"), "FAIL", note)

    def test_strict_mode_differs_from_default(self):  # RV15-08
        self.assertEqual(self.gate("Studies Global Health. Diabetic.", "She studies global health at university."), "FAIL")
        self.assertTrue(P.note_has_special_word("studies global health", strict=True))
        self.assertFalse(P.note_has_special_word("studies global health"))
        self.assertEqual(self.gate("Autism, diagnosed late", "My autism is part of how I work."), "FAIL")


class ProfileM15(unittest.TestCase):
    def special(self, name):
        return P._special_name(name)

    def test_where_the_person_lived_stays_special(self):  # RV15-03
        for n in ("lived_at_refugee_camp", "born_at_refugee_camp", "years_at_refugee_camp",
                  "childhood_at_refugee_camp", "studied_at_religious_school", "at_disability_school"):
            self.assertTrue(self.special(n), n)
        self.assertFalse(self.special("volunteer_refugee_camp"))
        self.assertFalse(self.special("volunteered_at_refugee_camp"))

    def test_note_words(self):  # RV15-04, 05
        for t in ("Volunteers with local churches every Sunday", "Sings in two churches", "unionised workplace"):
            self.assertTrue(P.note_has_special_word(t), t)
        for t in ("Ran a double-blinded trial for my MSc", "Supervisor: Dr Anna Christiansen",
                  "Hinduja Foundation grant 2024", "Family business sells window blinds", "double-blind trial"):
            self.assertFalse(P.note_has_special_word(t), t)
        for t in ("Christianity matters to me", "Hindus in my family", "Blindness since birth"):
            self.assertTrue(P.note_has_special_word(t), t)


class WordingM15(unittest.TestCase):
    def test_c4_and_c2(self):  # RV15-06, 07
        c4 = text("references/pack-c4-criteria.md")
        self.assertNotIn("mark the other direction UNCLEAR", c4)
        self.assertNotIn("say the direction in its `quote`", c4)
        self.assertIn("in `notes`", c4)
        self.assertIn("except on the deadline day", text("references/pack-c2-opportunities.md"))

    def test_p12_wording(self):  # CC-241
        self.assertIn("has not asked for a schedule", text("references/pack-c2-opportunities.md"))
        self.assertIn("quote that line for every UNCLEAR action", c4_text())


if __name__ == "__main__":
    unittest.main()
