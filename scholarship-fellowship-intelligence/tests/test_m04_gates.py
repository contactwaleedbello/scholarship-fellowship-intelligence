"""M04 tests: reviewer sets, review rounds, document hashes, and the six gates scripted in M04.

All data is synthetic (tests/fixtures/make_fixtures.py).
"""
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
sys.path.insert(0, os.path.join(HERE, "fixtures"))
import sfi_gates as G  # noqa: E402
import sfi_validate as V  # noqa: E402
import make_fixtures as F  # noqa: E402


def bundle(**kw):
    b = copy.deepcopy(F.BUNDLE_OK)
    b.update(kw)
    return b


def gate(b, name):
    errs = G.validate_bundle(b)
    assert errs == [], errs
    return next(g for g in G.run(b)["gates"] if g["gate"] == name)


def quiet(fn, argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(argv)


class SeededM04(unittest.TestCase):
    def test_each_new_seeded_defect_fails_its_gate(self):
        v = F.variants()
        for name, gname in [("central_self_reported", "G6"), ("numbers_disagree", "G9"),
                            ("mandatory_item_missing", "G10"), ("link_not_allowed", "G12"),
                            ("approval_out_of_date", "G15"), ("disclosure_misses_tool", "G17")]:
            with self.subTest(name=name):
                self.assertEqual(v[name]["expect_fail"], gname)
                self.assertEqual(gate(v[name]["bundle"], gname)["status"], "FAIL")


class ReviewerSets(unittest.TestCase):
    def test_only_the_two_sets_are_accepted(self):
        self.assertTrue(G.validate_bundle(bundle(required_reviewers=["RV1", "RV2", "RV3", "RV4"])))
        self.assertTrue(G.validate_bundle(bundle(required_reviewers=["P1", "P2"])))
        b = bundle(required_reviewers=[f"P{i}" for i in range(1, 11)], findings=[])
        b["review_reports"] = F.reports_for([], reviewers=[f"P{i}" for i in range(1, 11)])
        self.assertEqual(G.validate_bundle(b), [])
        self.assertEqual(gate(b, "G7")["status"], "PASS")

    def test_report_from_reviewer_outside_the_set_is_refused(self):
        b = bundle()
        b["review_reports"].append(F.reports_for([], reviewers=["P3"])[0])
        self.assertTrue(any("not in required_reviewers" in e for e in G.validate_bundle(b)))


class Rounds(unittest.TestCase):
    def two_round_bundle(self, fixed_high=True, recheck=2):
        b = bundle()
        f = dict(F.FINDINGS[0], finding_id="f-hi", severity="HIGH", reviewer="RV2",
                 status="FIXED" if fixed_high else "OPEN")
        if fixed_high:
            f["resolution"] = "Removed the unsupported number"
            if recheck:
                f["rechecked_in_round"] = recheck
        b["findings"] = F.FINDINGS + [f]
        b["review_reports"] = F.reports_for(b["findings"], b["documents"], rnd=1)
        return b

    def test_fixed_high_without_recheck_holds(self):
        b = self.two_round_bundle(recheck=None)
        g = gate(b, "G8")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("f-hi", g["detail"])

    def test_recheck_needs_a_report_from_that_round(self):
        b = self.two_round_bundle(recheck=2)
        self.assertEqual(gate(b, "G8")["status"], "HOLD")  # no round-2 reports yet
        b["review_reports"] += F.reports_for(b["findings"], b["documents"], rnd=2)
        g = gate(b, "G8")
        self.assertEqual(g["status"], "PASS", g["detail"])
        self.assertIn("round 2", g["detail"])

    def test_latest_round_must_be_complete(self):
        b = self.two_round_bundle(recheck=2)
        b["review_reports"] += F.reports_for(b["findings"], b["documents"], reviewers=("RV1", "RV2"), rnd=2)
        g = gate(b, "G7")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("RV3", g["detail"])

    def test_recheck_must_be_later_than_round(self):
        b = self.two_round_bundle(recheck=2)
        b["findings"][-1]["rechecked_in_round"] = 1
        self.assertTrue(G.validate_bundle(b))
        self.assertTrue(V.validate(dict(b["findings"][-1]), "review-finding"))

    def test_same_reviewer_twice_in_a_round_is_refused(self):
        b = bundle()
        b["review_reports"].append(copy.deepcopy(b["review_reports"][0]))
        self.assertTrue(any("twice in round 1" in e for e in G.validate_bundle(b)))

    def test_finding_listed_in_wrong_round_is_refused(self):
        b = bundle()
        b["review_reports"] += F.reports_for([], b["documents"], rnd=2)
        r2 = next(r for r in b["review_reports"] if r["reviewer"] == "RV3" and r.get("round") == 2)
        r2["finding_ids"] = ["f-001"]
        r2["report_text"] = json.dumps([{"finding_id": "f-001", "severity": "MEDIUM"}])
        self.assertTrue(any("another round" in e for e in G.validate_bundle(b)))

    def test_recorder_note_is_accepted_and_severity_still_kept(self):
        b = bundle()
        b["findings"][0]["recorder_note"] = "I think this is LOW."
        self.assertEqual(G.validate_bundle(b), [])
        b["findings"][0]["severity"] = "LOW"
        self.assertTrue(any("severity lowered" in e for e in G.validate_bundle(b)))


class DocumentHashes(unittest.TestCase):
    def test_changed_document_after_review_holds(self):
        b = bundle()
        b["documents"][0]["text"] += " One more sentence."
        g = gate(b, "G7")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("essay", g["detail"])

    def test_document_added_after_review_holds(self):
        b = bundle()
        b["documents"].append({"document_id": "cv", "text": "Synthetic CV."})
        self.assertIn("cv", gate(b, "G8")["detail"])

    def test_report_without_hashes_holds(self):
        b = bundle()
        for r in b["review_reports"]:
            del r["documents_sha256"]
        self.assertIn("documents_sha256", gate(b, "G7")["detail"])

    def test_bad_hash_is_refused(self):
        b = bundle()
        b["review_reports"][0]["documents_sha256"] = {"essay": "abc"}
        self.assertTrue(G.validate_bundle(b))

    def test_hash_documents_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.json")
            with open(p, "w") as f:
                json.dump(F.BUNDLE_OK, f)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(G.main(["--hash-documents", p]), 0)
            self.assertEqual(json.loads(out.getvalue()), F.hashes(F.DOCUMENTS))
            with open(p, "w") as f:
                json.dump({"documents": [{"document_id": "x"}]}, f)
            self.assertEqual(quiet(G.main, ["--hash-documents", p]), 2)


class NewGates(unittest.TestCase):
    def test_g6_holds_when_nothing_is_marked(self):
        b = bundle()
        del b["claims"][0]["central"]
        self.assertEqual(gate(b, "G6")["status"], "HOLD")

    def test_g6_unlinked_central_claim_fails(self):
        b = bundle()
        F.add_claims(b, {"document_id": "essay", "claim_text": "x", "evidence_id": "ev-none",
                         "material": False, "central": True})
        self.assertEqual(gate(b, "G6")["status"], "FAIL")

    def test_g9_number_not_in_ledger_holds(self):
        b = bundle()
        F.add_claims(b, {"document_id": "essay", "claim_text": "a team of 4 engineers since 2022",
                         "evidence_id": "ev-work", "material": True})
        g = gate(b, "G9")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("'4'", g["detail"])

    def test_g9_same_numbers_across_documents_pass(self):
        b = bundle()
        F.add_claims(b, {"document_id": "essay", "claim_text": "since 2022", "evidence_id": "ev-work", "material": True},
                     {"document_id": "ai-disclosure", "claim_text": "since 2022", "evidence_id": "ev-work", "material": True})
        self.assertEqual(gate(b, "G9")["status"], "PASS")

    def test_g9_short_citation_is_not_a_clash(self):
        # M04 slice P2 (Sonnet): a CV's full citation and a proposal's "(2023)" were wrongly a FAIL.
        b = bundle()
        b["evidence"][0]["claim"] = "Paper (2023), Journal 12(3), 45-61"
        F.add_claims(b, {"document_id": "essay", "claim_text": "Paper (2023), Journal 12(3), 45-61",
                         "evidence_id": "ev-degree", "material": False},
                     {"document_id": "ai-disclosure", "claim_text": "my 2023 paper",
                      "evidence_id": "ev-degree", "material": False})
        self.assertEqual(gate(b, "G9")["status"], "PASS")

    def test_g10_missing_or_empty_list_holds(self):
        b = bundle()
        del b["mandatory_items"]
        self.assertEqual(gate(b, "G10")["status"], "HOLD")
        self.assertEqual(gate(bundle(mandatory_items=[]), "G10")["status"], "HOLD")

    def test_g12_each_rule(self):
        cases = [("no_markdown", None, "## Heading\nText"), ("must_contain", "Water", "No match here"),
                 ("must_not_contain", "towns", F.ESSAY), ("max_lines", 1, "one\ntwo")]
        for rule, value, text in cases:
            with self.subTest(rule=rule):
                b = bundle()
                b["documents"][0]["text"] = text
                b["review_reports"] = F.reports_for(b["findings"], b["documents"])
                r = {"document_id": "essay", "rule": rule}
                if value is not None:
                    r["value"] = value
                b["format_rules"] = [r]
                self.assertEqual(gate(b, "G12")["status"], "FAIL")

    def test_g12_rule_value_types(self):
        self.assertTrue(G.validate_bundle(bundle(format_rules=[{"document_id": "essay", "rule": "max_lines", "value": "3"}])))
        self.assertTrue(G.validate_bundle(bundle(format_rules=[{"document_id": "essay", "rule": "no_links", "value": "x"}])))
        self.assertTrue(G.validate_bundle(bundle(format_rules=[{"document_id": "essay", "rule": "spell_check"}])))
        self.assertEqual(gate(bundle(format_rules=[]), "G12")["status"], "PASS")
        self.assertEqual(gate(bundle(format_rules=[{"document_id": "cv", "rule": "no_links"}]), "G12")["status"], "HOLD")

    def test_g15_matching_approval_passes_and_future_date_refused(self):
        ok = {"approved_on": F.TODAY, "documents_sha256": F.hashes(F.DOCUMENTS)}
        self.assertIn("approved the current text", gate(bundle(candidate_approval=ok), "G15")["detail"])
        self.assertTrue(G.validate_bundle(bundle(candidate_approval=dict(ok, approved_on="2099-01-01"))))

    def test_g17_cases(self):
        b = bundle()
        del b["disclosure"]
        self.assertEqual(gate(b, "G17")["status"], "HOLD")
        b["ai_use_policy"]["disclosure_required"] = False
        self.assertEqual(gate(b, "G17")["status"], "PASS")
        del b["ai_use_policy"]["disclosure_required"]
        self.assertEqual(gate(b, "G17")["status"], "HOLD")
        self.assertTrue(G.validate_bundle(bundle(disclosure={"document_id": "nope"})))


class ReadyOnlyFromKnownEngine(unittest.TestCase):
    def test_validator_refuses_ready_from_older_engine(self):
        rep = G.run(copy.deepcopy(F.BUNDLE_OK))
        self.assertEqual(rep["release_label"], "READY_FOR_CANDIDATE_REVIEW")
        self.assertEqual(V.validate(rep, "gate-report"), [])
        rep["engine_version"] = "sfi_gates 1.2.0"
        self.assertTrue(any("accepted only from" in e for e in V.validate(rep, "gate-report")))


def rehash(b):
    """Re-record current document hashes in every review report (as a recorder would after re-review)."""
    for r in b["review_reports"]:
        r["documents_sha256"] = F.hashes(b["documents"])
    return b


def label(b):
    errs = G.validate_bundle(b)
    assert errs == [], errs
    return G.run(b)["release_label"]


class AdversarialM04(unittest.TestCase):
    """Regression tests for the M04 adversarial review (M04/02-adversarial-review.md)."""

    def two_rounds(self, b, round1_text=None, extra=()):
        for f in extra:
            b["findings"].append(f)
        r1 = F.reports_for(b["findings"], b["documents"], rnd=1)
        if round1_text:
            for r in r1:
                if r["reviewer"] == round1_text[0]:
                    r["report_text"] = round1_text[1]
        for r in r1:
            r["round"] = 1
        b["review_reports"] = r1 + F.reports_for([], b["documents"], rnd=2)
        return b

    def test_01_free_text_round_1_still_holds_after_structured_round_2(self):
        f = dict(F.FINDINGS[0], finding_id="f-009", reviewer="RV2", severity="LOW")
        b = self.two_rounds(bundle(), ("RV2", "f-009 CRITICAL: no evidence for the team of four. Must fix."), [f])
        g = gate(b, "G7")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("RV2 (round 1)", g["detail"])

    def test_02_round_prefixed_ids_record_a_second_round(self):
        b = bundle()
        f1 = dict(F.FINDINGS[0], finding_id="rv2-01", reviewer="RV2", severity="MEDIUM")
        b["findings"].append(f1)
        r1 = F.reports_for(b["findings"], b["documents"], rnd=1)
        for r in r1:
            r["round"] = 1
        f2 = dict(f1, finding_id="r2-rv2-01", round=2)
        r2 = F.reports_for([dict(f2, finding_id="rv2-01")], b["documents"], rnd=2)
        for r in r2:
            if r["reviewer"] == "RV2":
                r["finding_ids"] = ["r2-rv2-01"]
        b["findings"].append(f2)
        b["review_reports"] = r1 + r2
        self.assertEqual(G.validate_bundle(b), [])
        self.assertEqual(gate(b, "G7")["status"], "PASS")

    def test_02_a_missing_earlier_round_holds(self):
        b = bundle()
        for f in b["findings"]:
            f["round"] = 2
        b["review_reports"] = F.reports_for(b["findings"], b["documents"], rnd=2)
        g = gate(b, "G8")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("round(s) 1", g["detail"])

    def test_03_fixed_finding_whose_quote_is_still_there_holds(self):
        f = dict(F.FINDINGS[0], finding_id="f-010", reviewer="RV2", severity="CRITICAL", status="FIXED",
                 resolution="fixed", rechecked_in_round=2, quote="I lead a team of four")
        b = self.two_rounds(bundle(), extra=[f])
        g = gate(b, "G7")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("still in a document", g["detail"])

    def test_04_no_central_claim_holds(self):
        b = bundle()
        b["claims"][0]["central"] = False
        self.assertEqual(gate(b, "G6")["status"], "HOLD")
        b = bundle()
        del b["claims"][0]["central"]
        self.assertEqual(gate(b, "G6")["status"], "HOLD")

    def test_05_claim_that_does_not_quote_its_document_holds(self):
        b = bundle()
        b["documents"][0]["text"] = b["documents"][0]["text"].replace("three years", "9 years")
        rehash(b)
        for g in ("G4", "G6", "G9"):
            self.assertEqual(gate(b, g)["status"], "HOLD", g)
        self.assertNotEqual(label(b), "READY_FOR_CANDIDATE_REVIEW")

    def test_06_must_not_contain_sees_through_zero_width_characters(self):
        b = bundle(format_rules=[{"document_id": "essay", "rule": "must_not_contain", "value": "ChatGPT"}])
        b["documents"][0]["text"] += " I drafted this with Chat\u200bGPT."
        rehash(b)
        self.assertEqual(gate(b, "G12")["status"], "FAIL")

    def test_07_wider_markdown_and_link_patterns(self):
        # M05 RR-06: heuristic matches (numbered lines, single-asterisk italics, bare domains) give HOLD.
        for extra, want in (("\n1. First point\n2. Second point", "HOLD"), ("\n| a | b |\n|---|---|", "FAIL"),
                            ("\nUse `code` here", "FAIL"), ("\n*italic emphasis* here", "HOLD")):
            b = bundle(format_rules=[{"document_id": "essay", "rule": "no_markdown"}])
            b["documents"][0]["text"] += extra
            self.assertEqual(gate(rehash(b), "G12")["status"], want, extra)
        for extra, want in ((" See example.org/me", "FAIL"), (" See example.org now", "HOLD"),
                            (" Mail me via mailto:office", "FAIL")):  # ADV-M05-19: a domain with a path is sure
            b = bundle(format_rules=[{"document_id": "essay", "rule": "no_links"}])
            b["documents"][0]["text"] += extra
            self.assertEqual(gate(rehash(b), "G12")["status"], want, extra)
        b = bundle(format_rules=[{"document_id": "essay", "rule": "no_links"},
                                 {"document_id": "essay", "rule": "no_markdown"}])
        self.assertEqual(gate(b, "G12")["status"], "PASS")

    def test_08_disclosure_tool_names_match_whole_words(self):
        b = bundle()
        b["documents"][1]["text"] = "Claudette, my friend, checked spelling."
        self.assertEqual(gate(rehash(b), "G17")["status"], "FAIL")

    def test_09_verify_refuses_a_list_and_a_zero_for_false(self):
        b = bundle()
        rep = G.run(b)
        with tempfile.TemporaryDirectory() as t:
            bp, rp = os.path.join(t, "b.json"), os.path.join(t, "r.json")
            json.dump(b, open(bp, "w"))
            json.dump([], open(rp, "w"))
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(G.main(["--bundle", bp, "--verify", rp]), 2)
            rep["offline"] = 0
            json.dump(rep, open(rp, "w"))
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(G.main(["--bundle", bp, "--verify", rp]), 1)

    def test_10_g14_scans_recorder_note_and_resolution(self):
        val = next(f["value"] for f in F.BUNDLE_OK["profile"]["fields"].values()
                   if f["sensitivity"] == "SPECIAL_CATEGORY")
        for key in ("recorder_note", "resolution", "waiver_reason"):
            b = bundle()
            b["findings"][0][key] = f"note: {val}"
            g = G.g14(b)  # M05 RR-02 and RR-12: scanned, reported as a warning
            self.assertEqual(g["status"], "PASS", key)
            self.assertIn(f"finding {b['findings'][0]['finding_id']}", g["detail"], key)


if __name__ == "__main__":
    unittest.main()
