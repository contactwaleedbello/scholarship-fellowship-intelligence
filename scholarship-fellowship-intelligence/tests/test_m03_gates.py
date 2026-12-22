"""Tests for the M03 gate-engine changes: fit re-computation, review-report links, report hash and
--verify. Synthetic data only.  Run from the skill folder:  python3 -I -m unittest discover -s tests -v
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures"))

import sfi_validate as V  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_fit as FIT  # noqa: E402
import make_fixtures as F  # noqa: E402


def bundle():
    return copy.deepcopy(F.BUNDLE_OK)


def draft():
    d = copy.deepcopy(F.FIT)
    for k in FIT.COMPUTED:
        d.pop(k, None)
    return d


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a)


class Fit(unittest.TestCase):
    def test_compute_matches_fixture(self):
        rec = FIT.complete(F.RUBRIC, draft())
        self.assertEqual((rec["total"], rec["band"]), (71.5, "STRONG"))
        self.assertNotIn("below_minimum", rec)
        self.assertEqual(FIT.check(F.RUBRIC, rec), [])

    def test_half_up_rounding(self):
        r = copy.deepcopy(F.RUBRIC)
        r["criteria"] = [dict(r["criteria"][0], weight=0.5, minimum_score=0),
                         dict(r["criteria"][1], weight=0.5)]
        total, _, _ = FIT.compute(r, [{"criterion_id": "leadership", "score": 70},
                                      {"criterion_id": "impact", "score": 70.1}])
        self.assertEqual(total, 70.1)  # 70.05 rounds half-up

    def test_below_minimum_recorded(self):
        d = draft()
        d["scores"][0]["score"] = 40
        rec = FIT.complete(F.RUBRIC, d)
        self.assertEqual(rec["below_minimum"], ["leadership"])

    def test_draft_with_computed_fields_refused(self):
        with self.assertRaises(FIT.FitError):
            FIT.complete(F.RUBRIC, copy.deepcopy(F.FIT))

    def test_missing_or_extra_or_repeated_criterion(self):
        for change in (lambda s: s.pop(), lambda s: s.append(dict(s[0], criterion_id="luck")),
                       lambda s: s.append(dict(s[0]))):
            d = draft()
            change(d["scores"])
            with self.assertRaises(FIT.FitError):
                FIT.complete(F.RUBRIC, d)

    def test_rubric_mismatch(self):
        d = draft()
        d["rubric_id"] = "other-rubric"
        with self.assertRaises(FIT.FitError):
            FIT.complete(F.RUBRIC, d)

    def test_hand_edited_total_caught_by_gates(self):
        b = bundle()
        b["fit"]["total"] = 79.0  # still inside the score range and band-consistent with STRONG
        errs = G.validate_bundle(b)
        self.assertTrue(any("total" in e for e in errs), errs)

    def test_missing_minimum_flag_caught_by_gates(self):
        b = bundle()
        b["fit"]["scores"][0]["score"] = 40
        b["fit"]["total"] = 55.5
        b["fit"]["band"] = "CONDITIONAL_FIT"
        errs = G.validate_bundle(b)
        self.assertTrue(any("below_minimum" in e for e in errs), errs)

    def test_fit_needs_rubric_and_same_candidate(self):
        b = bundle()
        del b["rubric"]
        self.assertTrue(G.validate_bundle(b))
        b = bundle()
        b["fit"]["candidate_id"] = "synth-cand-02"
        self.assertTrue(any("candidate" in e for e in G.validate_bundle(b)))


class ReviewLinks(unittest.TestCase):
    def test_ok_bundle_links(self):
        self.assertEqual(G.validate_bundle(bundle()), [])

    def test_dropped_finding_detected(self):
        b = bundle()
        b["findings"] = []  # RV3's report still lists f-001
        self.assertTrue(any("dropped" in e for e in G.validate_bundle(b)))

    def test_unlisted_finding_detected(self):
        b = bundle()
        b["findings"].append(dict(F.FINDINGS[0], finding_id="f-099", severity="HIGH"))
        self.assertTrue(any("not listed" in e for e in G.validate_bundle(b)))

    def test_finding_id_must_be_in_raw_text(self):
        b = bundle()
        r = next(r for r in b["review_reports"] if r["reviewer"] == "RV3")
        r["report_text"] = "Reviewer RV3 report. All fine."
        self.assertTrue(any("raw report text" in e for e in G.validate_bundle(b)))

    def test_finding_from_unknown_reviewer(self):
        b = bundle()
        b["findings"].append(dict(F.FINDINGS[0], finding_id="f-050", reviewer="RV-9"))
        self.assertTrue(any("no review report" in e for e in G.validate_bundle(b)))

    def test_isolation_label_must_match(self):
        b = bundle()
        next(r for r in b["review_reports"] if r["reviewer"] == "RV3")["isolation"] = "NOT_ISOLATED"
        self.assertTrue(any("isolation" in e for e in G.validate_bundle(b)))

    def test_duplicate_reviewer_and_future_date(self):
        b = bundle()
        b["review_reports"].append(copy.deepcopy(b["review_reports"][0]))
        self.assertTrue(any("twice" in e for e in G.validate_bundle(b)))
        b = bundle()
        b["review_reports"][0]["completed_on"] = "2099-01-01"
        self.assertTrue(any("after today" in e for e in G.validate_bundle(b)))

    def test_script_findings_need_no_report(self):
        b = bundle()
        b["findings"].append(dict(F.FINDINGS[0], finding_id="f-060", reviewer="sfi_gates", isolation="SCRIPT"))
        self.assertEqual(G.validate_bundle(b), [])

    def test_script_isolation_needs_script_reviewer(self):
        # ADV-07: any finding could be marked SCRIPT to skip linking.
        b = bundle()
        b["findings"].append(dict(F.FINDINGS[0], finding_id="f-061", reviewer="RV1", isolation="SCRIPT"))
        self.assertTrue(any("script reviewer" in e for e in G.validate_bundle(b)))

    def test_unrecorded_finding_in_structured_report_detected(self):
        # ADV-07: a CRITICAL in the raw report but in neither finding_ids nor findings.
        b = bundle()
        r = b["review_reports"][0]
        items = json.loads(r["report_text"].split("\n")[0])
        items.append({"finding_id": "f-009", "severity": "CRITICAL", "quote": "x", "issue": "invented award"})
        r["report_text"] = json.dumps(items)
        self.assertTrue(any("f-009" in e and "not recorded" in e for e in G.validate_bundle(b)))

    def test_lowered_severity_detected(self):
        b = bundle()
        r = next(r for r in b["review_reports"] if r["finding_ids"])
        items = json.loads(r["report_text"].split("\n")[0])
        items[0]["severity"] = "CRITICAL"
        r["report_text"] = json.dumps(items)
        self.assertTrue(any("severity lowered" in e for e in G.validate_bundle(b)))

    def test_ids_match_as_whole_tokens(self):
        b = bundle()
        r = next(r for r in b["review_reports"] if r["finding_ids"])
        fid = r["finding_ids"][0]
        r["report_text"] = f"Finding {fid}0 only."
        self.assertTrue(any("raw report text" in e for e in G.validate_bundle(b)))

    def test_unstructured_report_gives_hold(self):
        b = bundle()
        for r in b["review_reports"]:
            r["report_text"] = "Plain text. " + " ".join(r["finding_ids"])
        self.assertEqual(G.validate_bundle(b), [])
        g7 = next(g for g in G.run(b)["gates"] if g["gate"] == "G7")
        self.assertEqual(g7["status"], "HOLD")
        self.assertIn("structured", g7["detail"])

    def test_old_key_gets_clear_error(self):
        b = bundle()
        b["reviews_completed"] = ["RV1"]
        self.assertTrue(any("replaced in M03" in e for e in G.validate_bundle(b)))

    def test_no_reports_means_hold(self):
        b = bundle()
        del b["review_reports"]
        b["findings"] = []
        rep = G.run(b)
        self.assertEqual(next(g for g in rep["gates"] if g["gate"] == "G7")["status"], "HOLD")


class ReportIntegrity(unittest.TestCase):
    def test_report_has_engine_and_hash(self):
        rep = G.run(bundle())
        self.assertEqual(rep["engine_version"], G.ENGINE_VERSION)
        self.assertEqual(len(rep["input_sha256"]), 64)
        self.assertEqual(len(rep["review_reports"]), 5)
        self.assertEqual(V.validate(rep, "gate-report"), [])

    def test_hash_is_stable_and_sensitive(self):
        a, b = bundle(), bundle()
        self.assertEqual(G.bundle_hash(a), G.bundle_hash(b))
        b["documents"][0]["text"] += " "
        self.assertNotEqual(G.bundle_hash(a), G.bundle_hash(b))

    def test_verify_accepts_real_and_rejects_forged(self):
        d = tempfile.mkdtemp()
        bp, rp = os.path.join(d, "b.json"), os.path.join(d, "r.json")
        with open(bp, "w") as f:
            json.dump(bundle(), f)
        self.assertEqual(quiet(G.main, ["--bundle", bp, "--out", rp]), 0)
        self.assertEqual(quiet(G.main, ["--bundle", bp, "--verify", rp]), 0)
        with open(rp) as f:
            rep = json.load(f)
        for g in rep["gates"]:
            if g["gate"] == "G6":  # PASS in a real run: forge a different result
                g["status"] = "HOLD"
        with open(rp, "w") as f:
            json.dump(rep, f)
        self.assertEqual(quiet(G.main, ["--bundle", bp, "--verify", rp]), 1)

    def test_ready_needs_engine_fields(self):
        rep = G.run(bundle())
        for g in rep["gates"]:
            g["status"], g["detail"] = "PASS", "forged"
        rep["release_label"] = "READY_FOR_CANDIDATE_REVIEW"
        self.assertEqual(V.validate(rep, "gate-report"), [])
        del rep["engine_version"]
        self.assertTrue(V.validate(rep, "gate-report"))


class FitCli(unittest.TestCase):
    def test_compute_and_check_cli(self):
        d = tempfile.mkdtemp()
        rp, dp, fp = (os.path.join(d, n) for n in ("r.json", "d.json", "f.json"))
        with open(rp, "w") as f:
            json.dump(F.RUBRIC, f)
        with open(dp, "w") as f:
            json.dump(draft(), f)
        self.assertEqual(quiet(FIT.main, ["compute", "--rubric", rp, "--draft", dp, "--out", fp]), 0)
        self.assertEqual(quiet(FIT.main, ["check", "--rubric", rp, "--fit", fp]), 0)
        with open(fp) as f:
            rec = json.load(f)
        rec["total"] = 80.0
        rec["band"] = "STRONG"
        with open(fp, "w") as f:
            json.dump(rec, f)
        self.assertEqual(quiet(FIT.main, ["check", "--rubric", rp, "--fit", fp]), 1)
        self.assertEqual(quiet(FIT.main, ["compute", "--rubric", rp, "--draft", fp]), 1)


class ReviewRemediation(unittest.TestCase):
    """Checks added after the M03 adversarial review (ADV-11 to ADV-15)."""

    def gate(self, b, g):
        return next(x for x in G.run(b)["gates"] if x["gate"] == g)

    def test_g16_catches_hidden_and_other_placeholders(self):
        for text in ("Fact [EVIDENCE\u200bNEEDED]", "Fact [EVIDENCE: NEEDED]", "Fact [TODO: add result]",
                     "Fact [INSERT number]", "We helped XX households"):
            b = bundle()
            b["documents"][0]["text"] = text
            b["word_checks"] = []
            self.assertEqual(self.gate(b, "G16")["status"], "FAIL", text)

    def test_g3_upcoming_is_hold(self):
        b = bundle()
        b["opportunity"]["window_status"] = "UPCOMING"
        self.assertEqual(self.gate(b, "G3")["status"], "HOLD")
        b["opportunity"]["window_status"] = "CLOSED"
        self.assertEqual(self.gate(b, "G3")["status"], "FAIL")

    def test_g11_names_unit_and_unchecked_documents(self):
        b = bundle()
        b["documents"].append({"document_id": "cv", "text": "word " * 5000})
        b["word_checks"] = [{"document_id": "essay", "limit": 5000, "unit": "characters"}]
        detail = self.gate(b, "G11")["detail"]
        self.assertIn("all characters", detail)
        self.assertNotIn("whitespace", detail)
        self.assertIn("no limit checked for: ai-disclosure, cv", detail)

    def test_rubric_from_another_programme_refused(self):
        b = bundle()
        b["rubric"] = dict(b["rubric"], opportunity_id="other-programme")
        self.assertTrue(any("bundle.rubric" in e for e in G.validate_bundle(b)))

    def test_verify_reports_older_engine(self):
        import tempfile, os, contextlib, io
        d = tempfile.mkdtemp()
        bp, rp = os.path.join(d, "b.json"), os.path.join(d, "r.json")
        b = bundle()
        rep = G.run(b)
        rep["engine_version"] = "sfi_gates 0.9.0"
        with open(bp, "w") as f:
            json.dump(b, f)
        with open(rp, "w") as f:
            json.dump(rep, f)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(G.main(["--bundle", bp, "--verify", rp]), 4)


if __name__ == "__main__":
    unittest.main()
