"""M05 tests: fixes for the re-review of the M04 gate fixes (RR-01 to RR-13, M05/02-rereview-m04-fixes.md).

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
import make_fixtures as F  # noqa: E402


def bundle():
    return copy.deepcopy(F.BUNDLE_OK)


def rehash(b):
    for r in b["review_reports"]:
        r["documents_sha256"] = F.hashes(b["documents"])
    return b


def run(b):
    errs = G.validate_bundle(rehash(b))
    assert errs == [], errs
    return G.run(b)


def gate(b, name):
    return next(g for g in run(b)["gates"] if g["gate"] == name)


def report(rv, b, rnd):
    return next(r for r in b["review_reports"] if r["reviewer"] == rv and r.get("round", 1) == rnd)


def add_round2(b):
    for r in list(b["review_reports"]):
        r["round"] = 1
        n = copy.deepcopy(r)
        n.update(round=2, finding_ids=[], report_text="[]")
        b["review_reports"].append(n)
    return b


def fixed_high(b, quote, **kw):
    """RV2 reports a HIGH finding in round 1 with this quote; it is FIXED and re-checked in round 2."""
    r1 = report("RV2", b, 1)
    r1["report_text"] = json.dumps([{"finding_id": "f-010", "severity": "HIGH", "quote": quote, "issue": "x"}])
    r1["finding_ids"] = ["f-010"]
    f = dict(F.BUNDLE_OK["findings"][0], finding_id="f-010", reviewer="RV2", round=1, severity="HIGH",
             status="FIXED", quote=quote, issue="x", resolution="fixed", rechecked_in_round=2)
    f.update(kw)
    b["findings"].append(f)
    return b


class QuoteKeptOnPurpose(unittest.TestCase):  # RR-01, RR-07
    def test_evidence_added_passes_with_a_note(self):
        b = fixed_high(add_round2(bundle()), "I lead a team of four.", fix_kind="EVIDENCE_ADDED")
        b["claims"].append({"document_id": "essay", "claim_text": "I lead a team of four", "evidence_id": "ev-degree", "material": True})
        g = gate(b, "G8")
        self.assertEqual(g["status"], "PASS", g["detail"])
        self.assertIn("f-010 (EVIDENCE_ADDED)", g["detail"])

    def test_adv_m05_02_fix_kind_must_be_shown(self):
        # EVIDENCE_ADDED with no claim on the quote, or a claim on weak evidence: HOLD
        b = fixed_high(add_round2(bundle()), "I lead a team of four.", fix_kind="EVIDENCE_ADDED")
        self.assertEqual(gate(b, "G8")["status"], "HOLD")
        b["claims"].append({"document_id": "essay", "claim_text": "I lead a team of four", "evidence_id": "ev-award", "material": True})
        self.assertEqual(gate(b, "G8")["status"], "HOLD")
        # TEXT_ADDED with the documents unchanged since round 1: HOLD
        b = fixed_high(add_round2(bundle()), "I lead a team of four.", fix_kind="TEXT_ADDED")
        g = gate(b, "G8")
        self.assertEqual(g["status"], "HOLD", g["detail"])
        self.assertIn("unchanged since round 1", g["detail"])
        # TEXT_ADDED where round 1 saw an older version: PASS
        b = fixed_high(add_round2(bundle()), "I lead a team of four.", fix_kind="TEXT_ADDED")
        rehash(b)
        for r in b["review_reports"]:
            if r["round"] == 1:
                r["documents_sha256"] = {k: "0" * 64 for k in r["documents_sha256"]}
        self.assertEqual(G.validate_bundle(b), [])
        g = next(x for x in G.run(b)["gates"] if x["gate"] == "G8")
        self.assertEqual(g["status"], "PASS", g["detail"])

    def test_text_changed_or_unset_still_holds(self):
        for kw in ({}, {"fix_kind": "TEXT_CHANGED"}):
            b = fixed_high(add_round2(bundle()), "I lead a team of four.", **kw)
            self.assertEqual(gate(b, "G8")["status"], "HOLD", kw)

    def test_short_ellipsis_and_curly_quotes_are_caught(self):
        for q in ("team of four", "I lead a team of four…", "I’ve spent three years"):
            b = add_round2(bundle())
            b["documents"][0]["text"] = b["documents"][0]["text"].replace("I have", "I've")
            fixed_high(b, q)
            self.assertEqual(gate(b, "G8")["status"], "HOLD", q)

    def test_recorded_quote_must_match_the_raw_report(self):
        b = fixed_high(add_round2(bundle()), "I lead a team of four.")
        b["findings"][-1]["quote"] = "I lead a team of 4."
        errs = G.validate_bundle(rehash(b))
        self.assertTrue(any("quote differs from the raw report" in e for e in errs), errs)


class SpecialCategoryInFindings(unittest.TestCase):  # RR-02, RR-12
    def test_honest_fixed_finding_does_not_block(self):
        b = fixed_high(add_round2(bundle()), "I manage my Type 1 diabetes while doing fieldwork")
        g = gate(b, "G14")
        self.assertEqual(g["status"], "PASS")
        self.assertIn("WARNING", g["detail"])
        self.assertEqual(run(b)["release_label"], "READY_FOR_CANDIDATE_REVIEW")

    def test_value_in_a_document_still_fails(self):
        b = bundle()
        b["documents"][0]["text"] += " I manage Type 1 diabetes."
        self.assertEqual(gate(b, "G14")["status"], "FAIL")


class EveryReviewerEveryRound(unittest.TestCase):  # RR-03
    def test_dropped_round1_reports_hold(self):
        b = add_round2(bundle())
        b["review_reports"] = [r for r in b["review_reports"]
                               if r["round"] == 2 or r["reviewer"] in ("RV1", "RV3")]
        g = gate(b, "G7")
        self.assertEqual(g["status"], "HOLD")
        self.assertIn("round 1: RV2, RV4, RV4b", g["detail"])


class JsonThenProse(unittest.TestCase):  # RR-04
    def test_finding_outside_the_json_is_refused(self):
        b = bundle()
        r = report("RV2", b, 1)
        r["report_text"] = "[]\nAlso f-009 CRITICAL: team of four unsupported."
        r["finding_ids"] = ["f-009"]
        b["findings"].append(dict(b["findings"][0], finding_id="f-009", reviewer="RV2", severity="LOW"))
        errs = G.validate_bundle(rehash(b))
        self.assertTrue(any("not in the report's JSON findings" in e for e in errs), errs)


class NumberLeftOutOfQuote(unittest.TestCase):  # RR-05
    def test_claim_that_drops_the_number_holds(self):
        b = bundle()
        b["documents"][0]["text"] = b["documents"][0]["text"].replace("three years", "9 years")
        for q in ("years testing water", "water"):
            b["claims"][0]["claim_text"] = q
            g = gate(b, "G9")
            self.assertEqual(g["status"], "HOLD", q)
            self.assertIn("['9']", g["detail"])

    def test_number_in_another_sentence_is_not_counted(self):
        b = bundle()
        b["documents"][0]["text"] += " We met 12 councils."
        self.assertEqual(gate(b, "G9")["status"], "PASS")


class SentenceNumbersM05(unittest.TestCase):  # ADV-M05-14, -15, -16
    def setup(self, text, claims):
        b = bundle()
        b["documents"][0]["text"] = text
        b["evidence"].append(dict(b["evidence"][1], evidence_id="ev-n1", claim="Raised 30,000 GBP"))
        b["evidence"].append(dict(b["evidence"][1], evidence_id="ev-n2", claim="Trained 12 staff"))
        b["claims"] = [{"document_id": "essay", "claim_text": c, "evidence_id": e, "material": True} for c, e in claims]
        return gate(b, "G9")

    def test_14_two_facts_two_entries_pass(self):
        g = self.setup("I raised 30,000 GBP and trained 12 staff.",
                       [("raised 30,000 GBP", "ev-n1"), ("trained 12 staff", "ev-n2")])
        self.assertEqual(g["status"], "PASS", g["detail"])

    def test_15_semicolon_colon_and_abbreviation_do_not_hide_a_number(self):
        for text in ("I raised funds for the lab: 40,000 GBP.", "I raised funds for the lab; the total was 40,000 GBP.",
                     "I raised funds for the lab of approx. 40,000 GBP."):
            g = self.setup(text, [("I raised funds for the lab", "ev-n1")])
            self.assertEqual(g["status"], "HOLD", text)
            self.assertIn("40000", g["detail"])

    def test_16_cv_lines_are_separate_and_names_with_digits_do_not_count(self):
        cv = "Led a team of four\nBudget 30,000 GBP\nCOVID-19 response volunteer"
        g = self.setup(cv, [("Led a team of four", "ev-n1")])
        self.assertEqual(g["status"], "PASS", g["detail"])
        g = self.setup("I led the COVID-19 testing team.", [("I led the COVID-19 testing team", "ev-n1")])
        self.assertEqual(g["status"], "PASS", g["detail"])

    def test_16_wrapped_prose_still_one_sentence(self):
        g = self.setup("I raised funds for the\nlab, 40,000 GBP in all.", [("I raised funds for the lab", "ev-n1")])
        self.assertEqual(g["status"], "HOLD", g["detail"])


class QuoteFormsM05(unittest.TestCase):  # ADV-M05-17, -18
    def test_17_real_hyphen_at_line_end_matches(self):
        b = bundle()
        b["documents"][0]["text"] = "I run an evidence-\nbased water testing service."
        b["claims"][0]["claim_text"] = "I run an evidence-based water testing service"
        self.assertEqual(G._unquoted(b), [])
        b["claims"][0]["claim_text"] = "I run an evidencebased water testing service"
        self.assertEqual(G._unquoted(b), [])

    def test_18_mid_quote_ellipsis_is_matched(self):
        b = fixed_high(add_round2(bundle()), "I have spent three years ... in small towns")
        self.assertEqual(gate(b, "G8")["status"], "HOLD")
        self.assertFalse(G._quote_in(G._quote_key("small towns ... I have spent"), b["documents"][0]["text"]))


class FormatHeuristics(unittest.TestCase):  # RR-06, RR-11
    def check(self, rule, text, want):
        b = bundle()
        b["format_rules"] = [{"document_id": "essay", "rule": rule}]
        b["documents"][0]["text"] += text
        self.assertEqual(gate(b, "G12")["status"], want, text)

    def test_honest_prose_holds_not_fails(self):
        for t in (" I worked at Booking.com.", " See ucl.ac.uk for details."):
            self.check("no_links", t, "HOLD")
        for t in ("\n2019. That was the year.", "\n1. I led the survey."):
            self.check("no_markdown", t, "HOLD")
        for t in ("\nTitle\n=====", "\nTitle\n-----", " ~~old~~ new"):  # found in the ADV-M05 re-run
            self.check("no_markdown", t, "HOLD")

    def test_sure_links_fail_and_more_forms_are_seen(self):
        for t in (" Mail me at a" + "@b.org", " https://x.org", " mailto:office"):
            self.check("no_links", t, "FAIL")
        for t in (" See example.de/me", " See bit.ly/abc", " See Example.org/apply"):  # ADV-M05-19: a path is sure
            self.check("no_links", t, "FAIL")
        self.check("no_links", " See Example.Org/apply", "HOLD")  # RR6-16: mixed-case ending with a path
        self.check("no_links", " See example.de for more.", "HOLD")
        for t in (" I attach cv.pdf and plan.docx.", " The file notes.txt lists them."):  # file names pass
            self.check("no_links", t, "PASS")

    def test_typos_and_upper_case_domains_pass(self):
        for t in (" He joined in 2019.Info sessions followed.", " It was the end.Co-founders left.",
                  " I built services on GOV.UK."):
            self.check("no_links", t, "PASS")


class QuoteFolding(unittest.TestCase):  # RR-08
    def test_punctuation_lookalikes_match(self):
        for doc, claim in (("I’ve spent three years testing water", "I've spent three years testing water"),
                           ("water – in towns", "water - in towns"),
                           ("three years test-\ning water", "three years testing water")):
            b = bundle()
            b["documents"][0]["text"] = doc
            b["claims"][0]["claim_text"] = claim
            self.assertEqual(G._unquoted(b), [], doc)


class FailNotHidden(unittest.TestCase):  # RR-09
    def test_central_self_reported_with_quote_slip_is_blocked(self):
        b = bundle()
        b["claims"][0]["claim_text"] = "three years’ testing water"
        ev = next(e for e in b["evidence"] if e["evidence_id"] == b["claims"][0]["evidence_id"])
        ev["state"] = "SELF_REPORTED"
        ev.pop("expires_on", None)
        g = gate(b, "G6")
        self.assertEqual(g["status"], "FAIL")
        self.assertIn("Also: each claim_text must quote", g["detail"])
        self.assertEqual(run(b)["release_label"], "BLOCKED")


class InvisibleAndLineBreaks(unittest.TestCase):  # RR-10
    def test_more_invisible_characters(self):
        for ch in ("\u034f", "\u180e", "\u202e", "\u2066"):
            b = bundle()
            b["format_rules"] = [{"document_id": "essay", "rule": "must_not_contain", "value": "ChatGPT"}]
            b["documents"][0]["text"] += f" I used Chat{ch}GPT."
            self.assertEqual(gate(b, "G12")["status"], "FAIL", repr(ch))

    def test_line_break_inside_a_phrase(self):
        b = bundle()
        b["format_rules"] = [{"document_id": "essay", "rule": "must_contain", "value": "regional programme"}]
        b["documents"][0]["text"] = b["documents"][0]["text"].replace("regional programme", "regional\nprogramme")
        self.assertEqual(gate(b, "G12")["status"], "PASS")
        b = bundle()
        b["assistance_log"][0]["tool"] = "Microsoft Copilot"
        b["documents"][1]["text"] = "I used Microsoft\nCopilot to check spelling."
        self.assertEqual(gate(b, "G17")["status"], "PASS")


class VerifyNamesExtraKey(unittest.TestCase):  # RR-13
    def test_null_extra_key_is_named(self):
        b = rehash(bundle())
        rep = dict(G.run(b), extra=None)
        with tempfile.TemporaryDirectory() as t:
            bp, rp = os.path.join(t, "b.json"), os.path.join(t, "r.json")
            for path, obj in ((bp, b), (rp, rep)):
                with open(path, "w") as f:
                    json.dump(obj, f)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = G.main(["--bundle", bp, "--verify", rp])
        self.assertEqual(code, 1)
        self.assertIn("in: extra", out.getvalue())


if __name__ == "__main__":
    unittest.main()
