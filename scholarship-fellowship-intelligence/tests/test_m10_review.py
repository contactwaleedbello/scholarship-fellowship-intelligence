"""M10: fixes for the independent review of the M09 fixes (RV10-01 to RV10-14). Synthetic data only.
Each test names the finding. The reviewer's reproduction scripts are in M10/eval/rereview/repro/."""
import os
import subprocess
import sys
import tempfile
import time
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import sfi_citations as C  # noqa: E402
import sfi_fetch as F  # noqa: E402
import sfi_profile as P  # noqa: E402


def text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class IdStripForms(unittest.TestCase):  # RV10-05, RV10-14
    def flagged(self, v):
        return P._id_value(v)

    def test_orcid_and_grant_forms_are_not_id_numbers(self):
        for v in ("ORCID iD: 0000-0002-1825-0097", "orcid.org/0000-0002-1825-0097", "My ORCID is 0000-0002-1825-0097",
                  "UKRI grant ref: EP/T012345/1", "EPSRC grant EP/T012345/1"):
            self.assertFalse(self.flagged(v), v)

    def test_a_bare_sixteen_digit_group_is_still_an_id(self):  # RV9-02 stays fixed
        self.assertTrue(self.flagged("0000-0002-1825-0097"))
        self.assertTrue(self.flagged("my number 4111 1111 1111 1111"))

    def test_long_money_number_is_fast(self):  # RV10-14
        t = time.time()
        self.flagged("GBP " + ",".join(["123"] * 20000))
        self.assertLess(time.time() - t, 2)


class SpecialNameSiblings(unittest.TestCase):  # RV10-08
    def test_close_siblings_are_flagged(self):
        for n in ("refugee_camp_resident", "refugee_programme_scholarship", "disability_programme_bursary",
                  "medical_school_deferral", "medical_training_suspension", "disability_course_extension"):
            self.assertTrue(P._special_name(n), n)


class LinkKeys(unittest.TestCase):  # RV10-06
    def keys(self, t):
        return [k for kind, k, _ in C.find(t) if kind == "URL"]

    def test_curly_quoted_link_before_cjk_or_dash(self):
        self.assertEqual(self.keys("\u8bf7\u770b\u2018https://a.example.org/x\u2019\u83b7\u53d6"), ["https://a.example.org/x"])
        self.assertEqual(self.keys("See \u2018https://a.example.org/x\u2019\u2014that page."), ["https://a.example.org/x"])

    def test_possessive_before_punctuation(self):
        self.assertEqual(self.keys("Read https://a.example.org/x\u2019s."), ["https://a.example.org/x"])
        self.assertEqual(self.keys("Read https://a.example.org/x\u2019s, then"), ["https://a.example.org/x"])

    def test_apostrophe_inside_a_path_stays(self):
        self.assertEqual(self.keys("https://a.example.org/it\u2019s-here"), ["https://a.example.org/it\u2019s-here"])


class TempStateLink(unittest.TestCase):  # RV10-09
    def test_a_link_at_the_temporary_path_is_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "victim.txt")
            with open(target, "w") as f:
                f.write("keep\n")
            sp = os.path.join(tmp, "state.json")
            os.symlink(target, sp + ".tmp")

            def opener(url):
                raise OSError("no network in this test")
            try:
                F.fetch("https://a.example.org/page", os.path.join(tmp, "out"), opener=opener, sleep=lambda s: None,
                        now=lambda: 1000.0, state_path=sp)
            except BaseException:
                pass
            with open(target) as f:
                self.assertEqual(f.read(), "keep\n")


class StoreCheckOnAFile(unittest.TestCase):  # RV10-10
    def test_existing_file_is_not_called_a_missing_folder(self):
        S = os.path.join(ROOT, "scripts", "sfi_store.py")
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "sfi-data")
            with open(p, "w") as f:
                f.write("not a folder\n")
            r = subprocess.run([sys.executable, "-I", "-B", S, "check", "--root", p], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("does not exist yet", r.stdout)


class WrittenRules(unittest.TestCase):  # RV10-01, RV10-02, RV10-04, RV10-13
    def test_delete_and_rebuild_names_what_else_goes(self):
        t = text("references/pack-c6-evidence.md")
        self.assertIn("AI-help log", t)
        self.assertIn("never say \"no AI help was used\" because the log is empty", t)

    def test_signed_no_ai_declaration_rule(self):
        t = text("references/rules-ai-use.md")
        self.assertIn("A signed \"no AI used\" declaration", t)
        self.assertIn("An empty log does not make it true", t)

    def test_banned_restricted_texts_agree(self):
        t = text("references/pack-c4-criteria.md")
        self.assertNotIn("is still CHECKED_BANNED when the bar covers", t)
        self.assertIn("allows even one use", t)
        self.assertIn("only when the page bars all generative AI help", t)

    def test_rule_9_names_the_draft_watchlist(self):
        self.assertIn("draft watchlist", text("SKILL.md"))


class SliceP7Wording(unittest.TestCase):  # CC-209 (SK-20 to SK-26)
    def test_translate_action_and_mapping(self):
        t = text("references/pack-c4-criteria.md")
        self.assertIn("Translation has a direction", t)
        self.assertIn("record translate YES", t)
        self.assertIn("suggest structure, outline and organise", t)

    def test_id_check_needs_no_digits(self):
        self.assertIn("Do not search for the digits", text("references/pack-c6-evidence.md"))

    def test_working_copies_rule(self):
        self.assertIn("list the files you wrote in `work/`", text("references/pack-c6-evidence.md"))

    def test_skill_rules_1_and_9(self):
        t = text("SKILL.md")
        self.assertIn("never turn it into a named month", t)
        self.assertIn("one yes covers exactly those", t)


class MonthRangeShape(unittest.TestCase):  # mutant SK-10b
    def test_a_range_without_exactly_one_colon_gets_the_plain_message(self):
        import sfi_dates as D
        for bad in ("2022-06", "2022-06:2022-09:2022-10"):
            with self.assertRaisesRegex(ValueError, "range must look like"):
                D.months_total([bad])


if __name__ == "__main__":
    unittest.main()
