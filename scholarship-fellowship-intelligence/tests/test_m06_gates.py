"""M06 gate fixes from the re-review of M05 (RR6-01, -02, -03, -04, -15, -16, -19, -24). Synthetic data only."""
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_gates as G  # noqa: E402
from test_m05_gates import bundle, rehash, add_round2, fixed_high, gate  # noqa: E402

QUOTE = "I lead a team of four."


class FixKindShown(unittest.TestCase):  # RR6-01, RR6-02
    def test_one_word_claim_does_not_show_evidence_added(self):
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="EVIDENCE_ADDED")
        b["claims"].append({"document_id": "essay", "claim_text": "team", "evidence_id": "ev-degree",
                            "material": True, "central": False})
        self.assertEqual(gate(rehash(b), "G8")["status"], "HOLD")

    def test_whole_quote_claim_in_another_document_does_not_count(self):
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="EVIDENCE_ADDED")
        b["claims"].append({"document_id": "ai-disclosure", "claim_text": "I lead a team of four",
                            "evidence_id": "ev-degree", "material": True, "central": False})
        self.assertEqual(gate(rehash(b), "G8")["status"], "HOLD")

    def test_whole_quote_claim_in_the_same_document_counts(self):
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="EVIDENCE_ADDED")
        b["claims"].append({"document_id": "essay", "claim_text": "I lead a team of four",
                            "evidence_id": "ev-degree", "material": True, "central": False})
        g = gate(rehash(b), "G8")
        self.assertEqual(g["status"], "PASS", g["detail"])
        self.assertIn("recorder's claim", g["detail"])

    def test_text_added_needs_a_change_in_the_document_holding_the_quote(self):
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="TEXT_ADDED")
        other = next(d for d in b["documents"] if d["document_id"] != "essay")
        other["text"] += " "
        self.assertEqual(gate(rehash(b), "G8")["status"], "HOLD")


    def after_round1(self, b, change):
        """Round 1 reviewed the bundle as it is; then change() edits it; round 2 records the edited versions."""
        rehash(b)
        change(b)
        for r in b["review_reports"]:
            if r["round"] == 2:
                r["documents_sha256"] = G.doc_hashes(b)
        return next(g for g in G.run(b)["gates"] if g["gate"] == "G8")

    def test_renamed_copy_of_reviewed_text_does_not_show_text_added(self):  # ADV-M06-06
        def copy_essay(b):
            essay = next(d for d in b["documents"] if d["document_id"] == "essay")
            b["documents"].append(dict(essay, document_id="essay-final"))
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="TEXT_ADDED")
        g = self.after_round1(b, copy_essay)
        self.assertEqual(g["status"], "HOLD", g["detail"])
        self.assertIn("unchanged", g["detail"])

    def test_changed_text_holding_the_quote_shows_text_added(self):
        def edit_essay(b):
            next(d for d in b["documents"] if d["document_id"] == "essay")["text"] += " I added the team's results."
        b = fixed_high(add_round2(bundle()), QUOTE, fix_kind="TEXT_ADDED")
        g = self.after_round1(b, edit_essay)
        self.assertEqual(g["status"], "PASS", g["detail"])

class Sentences(unittest.TestCase):  # RR6-03, -04, -19, -24
    def test_hard_wrap_is_joined(self):
        self.assertEqual(G._pieces("I raised funds for the\nlab: 40,000 GBP."),
                         ["i raised funds for the lab: 40,000 gbp."])

    def test_cv_lines_stay_apart(self):
        self.assertEqual(len(G._pieces("Led a team of four\nBudget 30,000 GBP")), 2)

    def test_lower_case_after_full_stop_is_not_a_new_sentence(self):
        self.assertEqual(len(G._pieces("I finished my Ph.D. with 40,000 GBP of grants.")), 1)
        self.assertEqual(len(G._pieces("Each day from 9 a.m. we tested 300 wells.")), 1)

    def test_new_sentence_still_splits(self):
        self.assertEqual(len(G._pieces("We met. Then 12 councils joined.")), 2)

    def test_double_hyphen_folds_to_a_dash(self):
        self.assertEqual(G._flat("water--and land"), G._flat("water \u2014 and land"))


class FormatPatterns(unittest.TestCase):  # RR6-15, RR6-16
    def status(self, rule, text):
        b = bundle()
        b["documents"][0]["text"] = text
        b["format_rules"] = [{"document_id": "essay", "rule": rule}]
        return gate(rehash(b), "G12")["status"]

    def test_long_endings_hold(self):
        self.assertEqual(self.status("no_links", "Apply through fellowship.example.education soon."), "HOLD")

    def test_mixed_case_host_with_path_holds(self):
        for t in ("My degree is a B.Sc/BEng in civil engineering.", "I studied at St.Andrews/Edinburgh."):
            self.assertEqual(self.status("no_links", t), "HOLD", t)

    def test_markdown_forms(self):
        self.assertEqual(self.status("no_markdown", "My results:\n```\ntests 120\n```\nThey improved."), "FAIL")
        self.assertEqual(self.status("no_markdown", "Year | Tests\n--- | ---\n2025 | 120"), "FAIL")
        self.assertEqual(self.status("no_markdown", "I lead a _small_ team."), "HOLD")
        self.assertEqual(self.status("no_markdown", "My file_name_here is fine."), "PASS")



class LinksAdvM06(unittest.TestCase):  # ADV-M06-18
    def status(self, text):
        b = bundle()
        b["documents"][0]["text"] = text
        b["format_rules"] = [{"document_id": "essay", "rule": "no_links"}]
        return gate(rehash(b), "G12")["status"]

    def test_idn_and_ip_links_fail(self):
        self.assertEqual(self.status("Apply at b\u00fccher.de/bewerbung today."), "FAIL")
        self.assertEqual(self.status("Apply at 203.0.113.5/apply today."), "FAIL")
        self.assertEqual(self.status("Apply at 203.0.113.5:8080/apply today."), "FAIL")

    def test_prose_numbers_and_versions_pass(self):
        self.assertEqual(self.status("We used version 1.2.3 and grew output by 4.5 per cent in 2023/24."), "PASS")
        self.assertEqual(self.status("I studied at Universit\u00e4t Wien from 2019 to 2021."), "PASS")

if __name__ == "__main__":
    unittest.main()
