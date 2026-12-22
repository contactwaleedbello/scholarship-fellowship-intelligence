"""Unit tests for sfi_validate and sfi_gates. Synthetic data only.

Run from the skill folder:  python3 -I -m unittest discover -s tests -v
"""
import copy
import json
import os
import subprocess
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures"))

import sfi_validate as V  # noqa: E402
import sfi_gates as G  # noqa: E402
import make_fixtures as F  # noqa: E402


def status(report, gate):
    return next(g["status"] for g in report["gates"] if g["gate"] == gate)


class SchemaFiles(unittest.TestCase):
    def test_every_contract_has_a_schema_that_parses(self):
        for c in V.CONTRACTS:
            s = V.load_schema(f"{c}.schema.json")
            self.assertEqual(s["title"], c)
            self.assertFalse(s["additionalProperties"])
            self.assertIn("schema_version", s["required"])

    def test_schemas_use_only_supported_keywords(self):
        ok = {"$schema", "$id", "title", "description", "type", "enum", "const", "required", "properties",
              "additionalProperties", "items", "minItems", "minimum", "maximum", "minLength", "maxLength", "pattern",
              "format", "$ref", "$defs"}

        def walk(node, path, in_props=False):
            if isinstance(node, dict):
                for k, v in node.items():
                    if in_props:
                        walk(v, f"{path}.{k}")
                        continue
                    self.assertIn(k, ok, f"unsupported keyword {k} at {path}")
                    walk(v, f"{path}.{k}", in_props=k in ("properties", "$defs"))
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")

        for c in V.CONTRACTS + ["common"]:
            walk(V.load_schema(f"{c}.schema.json"), c)

    def test_twelve_contracts(self):
        self.assertEqual(len(V.CONTRACTS), 12)


class Validator(unittest.TestCase):
    def test_fixtures_are_valid(self):
        self.assertEqual(V.validate(F.PROFILE, "candidate-profile"), [])
        self.assertEqual(V.validate(F.OPPORTUNITY, "opportunity"), [])
        self.assertEqual(V.validate(F.ELIGIBILITY, "eligibility"), [])
        for e in F.EVIDENCE:
            self.assertEqual(V.validate(e, "evidence-entry"), [])
        for f in F.FINDINGS:
            self.assertEqual(V.validate(f, "review-finding"), [])

    def test_unknown_field_rejected(self):
        r = dict(F.OPPORTUNITY, prestige="very high")
        self.assertTrue(any("unknown field" in e for e in V.validate(r, "opportunity")))

    def test_missing_cycle_rejected(self):
        r = dict(F.OPPORTUNITY)
        del r["cycle"]
        self.assertTrue(any("cycle" in e for e in V.validate(r, "opportunity")))

    def test_bad_date_rejected(self):
        r = dict(F.OPPORTUNITY, checked_on="2026-02-30")
        self.assertTrue(V.validate(r, "opportunity"))

    def test_out_of_range_score_rejected_not_clamped(self):
        r = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
             "cycle": "2027", "rubric_id": "synth-rubric", "assessed_on": "2026-12-06",
             "scores": [{"criterion_id": "C1", "score": 150, "observed_evidence": [], "judgment": "x"}],
             "total": 80, "band": "STRONG", "label": "Provisional fit score. Not a probability of acceptance."}
        self.assertTrue(any("above maximum" in e for e in V.validate(r, "fit-result")))

    def test_boolean_is_not_a_number(self):
        r = copy.deepcopy(F.PROFILE)
        r["profile_version"] = True
        self.assertTrue(V.validate(r, "candidate-profile"))

    def test_conditional_needs_condition(self):
        r = copy.deepcopy(F.ELIGIBILITY)
        del r["criteria"][2]["condition_due"]
        self.assertTrue(any("CONDITIONAL needs condition_due" in e for e in V.validate(r, "eligibility")))

    def test_unknown_needs_question(self):
        r = copy.deepcopy(F.ELIGIBILITY)
        r["criteria"][0]["state"] = "UNKNOWN"
        self.assertTrue(any("question" in e for e in V.validate(r, "eligibility")))

    def test_fit_band_must_match_total(self):
        r = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
             "cycle": "2027", "rubric_id": "synth-rubric", "assessed_on": "2026-12-06",
             "scores": [{"criterion_id": "C1", "score": 60, "observed_evidence": [], "judgment": "Some field work."}],
             "total": 60, "band": "STRONG", "label": "Provisional fit score. Not a probability of acceptance."}
        self.assertTrue(any("does not match total" in e for e in V.validate(r, "fit-result")))
        r["band"] = "CONDITIONAL_FIT"
        self.assertEqual(V.validate(r, "fit-result"), [])

    def test_probability_wording_flagged(self):
        r = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
             "cycle": "2027", "rubric_id": "synth-rubric", "assessed_on": "2026-12-06",
             "scores": [{"criterion_id": "C1", "score": 90, "observed_evidence": [], "judgment": "Strong."}],
             "total": 90, "band": "HIGH_PRIORITY", "label": "Provisional fit score. Not a probability of acceptance.",
             "summary": "You have a good chance of being selected."}
        self.assertTrue(any("probability wording" in e for e in V.validate(r, "fit-result")))

    def test_fit_label_is_fixed(self):
        r = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
             "cycle": "2027", "rubric_id": "synth-rubric", "assessed_on": "2026-12-06",
             "scores": [{"criterion_id": "C1", "score": 90, "observed_evidence": [], "judgment": "Strong."}],
             "total": 90, "band": "HIGH_PRIORITY", "label": "90% likely"}
        self.assertTrue(V.validate(r, "fit-result"))

    def test_rubric_weights_sum_to_one(self):
        r = {"schema_version": "1.0", "rubric_id": "synth-rubric", "basis": "GENERIC_DEFAULT",
             "criteria": [{"criterion_id": "C1", "label": "a", "weight": 0.5},
                          {"criterion_id": "C2", "label": "b", "weight": 0.4}]}
        self.assertTrue(any("sum to" in e for e in V.validate(r, "rubric")))

    def test_published_rubric_needs_source_and_verbatim(self):
        r = {"schema_version": "1.0", "rubric_id": "synth-rubric", "basis": "PROGRAMME_PUBLISHED",
             "criteria": [{"criterion_id": "C1", "label": "a", "weight": 1}]}
        errs = V.validate(r, "rubric")
        self.assertTrue(any("source_id" in e for e in errs))
        self.assertTrue(any("verbatim" in e for e in errs))

    def test_policy_states(self):
        base = {"schema_version": "1.0", "opportunity_id": "synth-water-fellowship", "cycle": "2027"}
        self.assertEqual(V.validate(dict(base, state="NOT_YET_CHECKED"), "ai-use-policy"), [])
        self.assertTrue(V.validate(dict(base, state="CHECKED_SILENT"), "ai-use-policy"))
        self.assertTrue(V.validate(dict(base, state="CHECKED_RESTRICTED", checked_on="2026-12-01",
                                        source_id="SRC-SYN-01", policy_quote="q"), "ai-use-policy"))

    def _assist(self, **kw):
        r = {"schema_version": "1.0", "entry_id": "a-001", "candidate_id": "synth-cand-01", "document_id": "essay",
             "opportunity_id": "synth-water-fellowship", "cycle": "2027", "at": "2026-12-10T10:00:00Z",
             "tool": "Claude", "mode": "COACH", "action": "asked questions", "policy_state_at_time": "CHECKED_SILENT"}
        r.update(kw)
        return V.validate(r, "assistance-log-entry")

    def test_assistance_rules(self):
        self.assertEqual(self._assist(), [])
        self.assertTrue(self._assist(policy_state_at_time="NOT_YET_CHECKED"))
        self.assertEqual(self._assist(policy_state_at_time="NOT_YET_CHECKED", mode="MINIMUM"), [])
        self.assertTrue(self._assist(mode="DRAFT"))
        self.assertEqual(self._assist(mode="DRAFT", risk_acknowledged=True), [])
        self.assertTrue(self._assist(mode="DRAFT", risk_acknowledged=True, policy_state_at_time="CHECKED_BANNED"))
        # Reviewer-test finding: DRAFT under a RESTRICTED policy must fail even with acknowledgement.
        self.assertTrue(self._assist(mode="DRAFT", risk_acknowledged=True, policy_state_at_time="CHECKED_RESTRICTED"))

    def test_datetime_needs_timezone(self):
        self.assertTrue(self._assist(at="2026-12-10T10:00:00"))

    def test_high_finding_cannot_be_waived(self):
        f = dict(F.FINDINGS[0], severity="HIGH", status="WAIVED", waiver_reason="r", waived_by="CANDIDATE")
        self.assertTrue(V.validate(f, "review-finding"))
        f["severity"] = "MEDIUM"
        self.assertEqual(V.validate(f, "review-finding"), [])

    def test_only_candidate_confirms(self):
        e = dict(F.EVIDENCE[1], set_by="SFI")
        self.assertTrue(V.validate(e, "evidence-entry"))

    def test_deadline_needs_timezone(self):
        o = copy.deepcopy(F.OPPORTUNITY)
        del o["deadline"]["timezone"]
        self.assertTrue(any("timezone" in e for e in V.validate(o, "opportunity")))

    def test_source_confidence_ceiling(self):
        s = {"schema_version": "1.0", "source_id": "SRC-SYN-01", "title": "t", "url": "https://example.org/x",
             "retrieved": "2026-12-10", "tier": 1, "method": "SEARCH-SNIPPET", "confidence": "HIGH"}
        self.assertTrue(any("ceiling" in e for e in V.validate(s, "source-entry")))
        s["confidence"] = "MEDIUM"
        self.assertEqual(V.validate(s, "source-entry"), [])
        s["tier"] = 4
        self.assertTrue(any("tier 4" in e for e in V.validate(s, "source-entry")))
        s["confidence"] = "LOW"
        self.assertEqual(V.validate(s, "source-entry"), [])

    def test_profile_needs_consent(self):
        p = copy.deepcopy(F.PROFILE)
        p["consent"]["data_storage"] = False
        self.assertTrue(V.validate(p, "candidate-profile"))

    def test_gate_report_label_consistency(self):
        rep = {"schema_version": "1.0", "artifact_id": "x", "generated_at": "2026-12-10T00:00:00Z", "offline": False,
               "gates": [{"gate": "G1", "status": "FAIL", "detail": ""}], "release_label": "READY_FOR_CANDIDATE_REVIEW"}
        self.assertTrue(V.validate(rep, "gate-report"))
        rep["release_label"] = "HOLD"
        self.assertTrue(V.validate(rep, "gate-report"))
        rep["release_label"] = "DRAFT"
        self.assertTrue(V.validate(rep, "gate-report"))
        rep["release_label"] = "BLOCKED"
        self.assertEqual(V.validate(rep, "gate-report"), [])

    def test_tracker_and_rubric_minimal(self):
        t = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
             "cycle": "2027", "status": "PREPARING", "status_set_by": "SFI", "updated_on": "2026-12-10"}
        self.assertEqual(V.validate(t, "tracker-entry"), [])
        t["status"] = "SUBMITTED"
        self.assertTrue(V.validate(t, "tracker-entry"))
        t["status"] = "SUBMITTED_BY_CANDIDATE"
        self.assertTrue(V.validate(t, "tracker-entry"))
        t["status_set_by"] = "CANDIDATE"
        self.assertEqual(V.validate(t, "tracker-entry"), [])


class Gates(unittest.TestCase):
    def test_clean_bundle_passes_all_17_gates(self):
        self.assertEqual(G.validate_bundle(F.BUNDLE_OK), [])
        rep = G.run(copy.deepcopy(F.BUNDLE_OK))
        self.assertEqual(V.validate(rep, "gate-report"), [])
        self.assertNotIn("FAIL", [g["status"] for g in rep["gates"]])
        # M04: every gate is scripted, so a clean bundle can reach READY (and nothing above it).
        self.assertEqual(rep["release_label"], "READY_FOR_CANDIDATE_REVIEW")
        self.assertEqual({g["status"] for g in rep["gates"]}, {"PASS"})
        self.assertEqual(len(rep["gates"]), 17)

    def test_conditional_after_submission_passes_with_warning(self):
        rep = G.run(copy.deepcopy(F.BUNDLE_OK))
        g2 = next(g for g in rep["gates"] if g["gate"] == "G2")
        self.assertEqual(g2["status"], "PASS")
        self.assertIn("WARNING", g2["detail"])

    def test_every_seeded_defect_is_caught_by_its_gate(self):
        self.assertGreaterEqual(len(F.variants()), 20, "too few seeded defects; this test would check nothing (EV8-09)")
        for name, v in F.variants().items():
            with self.subTest(defect=name):
                self.assertEqual(G.validate_bundle(v["bundle"]), [], name)
                rep = G.run(v["bundle"])
                self.assertEqual(status(rep, v["expect_fail"]), "FAIL", name)
                self.assertEqual(rep["release_label"], "BLOCKED")

    def test_word_limit_boundary(self):
        b = copy.deepcopy(F.BUNDLE_OK)
        n = len(F.ESSAY.split())
        b["word_checks"][0]["limit"] = n
        self.assertEqual(status(G.run(b), "G11"), "PASS")
        g11 = [g for g in G.run(b)["gates"] if g["gate"] == "G11"][0]
        self.assertIn(f"{n}/{n} words", g11["detail"])
        b["word_checks"][0]["limit"] = n - 1
        self.assertEqual(status(G.run(b), "G11"), "FAIL")
        b["word_checks"] = [{"document_id": "essay", "limit": len(F.ESSAY), "unit": "characters"}]
        self.assertEqual(status(G.run(b), "G11"), "PASS")
        b["word_checks"][0]["limit"] = len(F.ESSAY) - 1
        self.assertEqual(status(G.run(b), "G11"), "FAIL")

    def test_offline_gives_hold_never_pass(self):
        b = copy.deepcopy(F.BUNDLE_OK)
        b["offline"] = True
        rep = G.run(b)
        self.assertEqual(status(rep, "G3"), "HOLD")
        self.assertEqual(status(rep, "G5"), "HOLD")

    def test_missing_reviewer_holds(self):
        b = copy.deepcopy(F.BUNDLE_OK)
        b["review_reports"] = [r for r in b["review_reports"] if r["reviewer"] != "RV4"]
        rep = G.run(b)
        self.assertEqual(status(rep, "G7"), "HOLD")
        self.assertIn("RV4", next(g["detail"] for g in rep["gates"] if g["gate"] == "G7"))

    def test_consented_special_category_passes(self):
        b = F.variants()["special_category_leak"]["bundle"]
        b["release_consent"] = ["health_condition"]
        self.assertEqual(status(G.run(b), "G14"), "PASS")

    def test_near_deadline_needs_fresh_check(self):
        b = copy.deepcopy(F.BUNDLE_OK)
        b["today"] = "2027-02-05"
        b["opportunity"]["checked_on"] = "2027-01-20"
        self.assertEqual(status(G.run(b), "G3"), "FAIL")
        b["opportunity"]["checked_on"] = "2027-02-01"
        self.assertEqual(status(G.run(b), "G3"), "PASS")

    def test_invalid_bundle_rejected(self):
        b = copy.deepcopy(F.BUNDLE_OK)
        del b["today"]
        self.assertTrue(G.validate_bundle(b))
        b = copy.deepcopy(F.BUNDLE_OK)
        b["findings"][0]["severity"] = "SEVERE"
        self.assertTrue(G.validate_bundle(b))

    def test_deterministic(self):
        a = json.dumps(G.run(copy.deepcopy(F.BUNDLE_OK)), sort_keys=True)
        b = json.dumps(G.run(copy.deepcopy(F.BUNDLE_OK)), sort_keys=True)
        self.assertEqual(a, b)


def B(**changes):
    b = copy.deepcopy(F.BUNDLE_OK)
    b.update(changes)
    return b


class AdversarialRegressions(unittest.TestCase):
    """One test per M02 adversarial finding (M02-ADV-nn), using the reviewer's failing input."""

    def test_adv01_wont_fix_and_unexplained_fixed(self):
        f = dict(F.FINDINGS[0], severity="CRITICAL", status="WONT_FIX")
        self.assertTrue(V.validate(f, "review-finding"))
        self.assertTrue(V.validate(dict(F.FINDINGS[0], severity="HIGH", status="FIXED"), "review-finding"))
        b = B()
        b["findings"] = [dict(F.FINDINGS[0], severity="CRITICAL", status="WAIVED", waiver_reason="r", waived_by="CANDIDATE")]
        self.assertTrue(G.validate_bundle(b))
        # Defence in depth: the gate itself blocks a non-FIXED CRITICAL even if validation were skipped.
        b["findings"] = [dict(F.FINDINGS[0], severity="CRITICAL", status="WONT_FIX")]
        self.assertEqual(status(G.run(b), "G7"), "FAIL")

    def test_adv02_unknown_bundle_key(self):
        b = B(Findings=[dict(F.FINDINGS[0], severity="CRITICAL")])
        self.assertTrue(any("unknown key" in e for e in G.validate_bundle(b)))

    def test_adv03_g4_fail_open(self):
        b = B(claims=[])
        self.assertEqual(status(G.run(b), "G4"), "HOLD")
        b = B(claims=["x"])
        self.assertTrue(G.validate_bundle(b))

    def test_adv04_identity(self):
        b = B()
        b["eligibility"] = dict(b["eligibility"], cycle="2025")
        self.assertTrue(G.validate_bundle(b))
        b = B()
        b["eligibility"] = dict(b["eligibility"], candidate_id="someone-else")
        self.assertTrue(G.validate_bundle(b))
        b = B()
        b["findings"] = [dict(F.FINDINGS[0], artifact_id="other")]
        self.assertTrue(G.validate_bundle(b))

    def test_adv05_http_official_url_rejected(self):
        self.assertTrue(V.validate(dict(F.OPPORTUNITY, official_url="http://scholarhub.example.net/x"), "opportunity"))

    def test_adv06_fr_c9_words(self):
        base = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
                "cycle": "2027", "rubric_id": "synth-rubric", "assessed_on": "2026-12-06",
                "scores": [{"criterion_id": "C1", "score": 90, "observed_evidence": [], "judgment": "Strong."}],
                "total": 90, "band": "HIGH_PRIORITY", "label": "Provisional fit score. Not a probability of acceptance."}
        for txt in ["High likelihood of selection.", "Fit 92% - strong.", "You will likely be selected.",
                    "An 85 percent match."]:
            with self.subTest(txt=txt):
                self.assertTrue(V.validate(dict(base, summary=txt), "fit-result"))

    def test_adv07_documents(self):
        self.assertTrue(G.validate_bundle(B(documents=[{"document_id": "essay"}])))
        dup = [{"document_id": "essay", "text": F.ESSAY}, {"document_id": "essay", "text": "short"}]
        self.assertTrue(G.validate_bundle(B(documents=dup)))
        b = B()
        del b["documents"]
        self.assertEqual(status(G.run(b), "G14"), "HOLD")

    def test_adv10_draft_needs_policy_permission(self):
        b = F.variants()["draft_not_permitted"]["bundle"]
        self.assertEqual(status(G.run(b), "G13"), "FAIL")
        b = copy.deepcopy(b)
        b["ai_use_policy"]["actions"][1]["permitted"] = "YES"
        self.assertEqual(status(G.run(b), "G13"), "PASS")
        b["ai_use_policy"]["state"] = "NOT_YET_CHECKED"
        self.assertTrue(G.validate_bundle(b) or status(G.run(b), "G13") != "PASS")

    def test_adv11_evidence_rules(self):
        e = dict(F.EVIDENCE[1])
        del e["expires_on"]
        self.assertTrue(V.validate(e, "evidence-entry"))
        self.assertTrue(V.validate(dict(F.EVIDENCE[1], expires_on="2099-01-01"), "evidence-entry"))
        v = dict(F.EVIDENCE[0], set_by="CANDIDATE")
        self.assertTrue(V.validate(v, "evidence-entry"))
        b = B()
        b["evidence"][1]["state"] = "SELF_REPORTED"
        b["evidence"][1]["set_by"] = "SFI"
        del b["evidence"][1]["expires_on"]
        g4 = next(g for g in G.run(b)["gates"] if g["gate"] == "G4")
        self.assertEqual(g4["status"], "PASS")
        self.assertIn("confirm before release", g4["detail"])

    def test_adv12_g5_needs_scan(self):
        b = B()
        del b["citation_scan"]
        self.assertEqual(status(G.run(b), "G5"), "HOLD")

    def test_adv13_malformed_input_no_crash(self):
        bad = [("eligibility", dict(F.ELIGIBILITY, criteria=["x"])), ("fit-result", {"summary": 5, "scores": ["x"]}),
               ("candidate-profile", dict(F.PROFILE, consent="yes")), ("source-entry", {"tier": [4]}),
               ("gate-report", {"gates": ["x"]}), ("rubric", {"criteria": ["x"]})]
        for c, r in bad:
            with self.subTest(c=c):
                self.assertTrue(V.validate(r, c))
        for k, v in [("offline", 0), ("documents", ["x"]), ("documents", {"essay": "x"}), ("word_checks", ["x"]),
                     ("citations", ["x"]), ("release_consent", None), ("required_reviewers", None),
                     ("documents", [{"document_id": "essay", "text": 123}])]:
            with self.subTest(k=k, v=v):
                self.assertTrue(G.validate_bundle(B(**{k: v})))

    def test_adv14_nan_and_totals(self):
        import io
        with self.assertRaises(ValueError):
            V.load_json(io.StringIO('{"total": NaN}'))
        r = {"schema_version": "1.0", "rubric_id": "synth-rubric", "basis": "GENERIC_DEFAULT",
             "criteria": [{"criterion_id": "C1", "label": "a", "weight": 0.5}, {"criterion_id": "C1", "label": "b", "weight": 0.5}]}
        self.assertTrue(any("unique" in e for e in V.validate(r, "rubric")))
        fit = {"schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
               "cycle": "2027", "rubric_id": "synth-rubric", "assessed_on": "2026-12-06",
               "scores": [{"criterion_id": "C1", "score": 10, "observed_evidence": [], "judgment": "Weak."}],
               "total": 95, "band": "HIGH_PRIORITY", "label": "Provisional fit score. Not a probability of acceptance."}
        self.assertTrue(V.validate(fit, "fit-result"))

    def test_adv15_forged_offline_report(self):
        gates = [{"gate": f"G{i}", "status": "PASS", "detail": ""} for i in range(1, 18)]
        rep = {"schema_version": "1.0", "artifact_id": "x", "generated_at": "2026-12-10T00:00:00Z", "offline": True,
               "gates": gates, "release_label": "READY_FOR_CANDIDATE_REVIEW"}
        self.assertTrue(V.validate(rep, "gate-report"))

    def test_adv16_placeholder_variants(self):
        for t in ["[EVIDENCE_NEEDED: x]", "[ EVIDENCE NEEDED ]", "[EVIDENCE\u00a0NEEDED: x]", "{EVIDENCE NEEDED}",
                  "EVIDENCE NEEDED: x", "[EVIDENCE NEEDED: team size"]:
            with self.subTest(t=t):
                b = B()
                b["documents"][0]["text"] = F.ESSAY + " " + t
                self.assertEqual(status(G.run(b), "G16"), "FAIL")

    def test_adv17_deadline_fields(self):
        o = copy.deepcopy(F.OPPORTUNITY)
        o["deadline"].update(timezone="banana")
        self.assertTrue(V.validate(o, "opportunity"))
        o = copy.deepcopy(F.OPPORTUNITY)
        o["deadline"].update(time="29:59")
        self.assertTrue(V.validate(o, "opportunity"))
        o = copy.deepcopy(F.OPPORTUNITY)
        o["deadline"].update(timezone_ambiguous=True)
        self.assertTrue(V.validate(o, "opportunity"))
        self.assertEqual(status(G.run(B(today="2027-02-15")), "G3"), "HOLD")

    def test_adv18_reviewer_list_types(self):
        self.assertTrue(G.validate_bundle(B(required_reviewers="RV1")))

    def test_adv19_short_special_category_value(self):
        b = B()
        b["profile"]["fields"]["health_condition"]["value"] = "MS"
        b["documents"][0]["text"] = F.ESSAY + " I live with MS."
        self.assertEqual(status(G.run(b), "G14"), "FAIL")
        b = B()
        b["findings"] = [dict(F.FINDINGS[0], quote="Living with type 1 diabetes")]
        # M05 RR-02: finding records stay in the store; a value there is a warning, not a FAIL.
        g = next(x for x in G.run(b)["gates"] if x["gate"] == "G14")
        self.assertEqual(g["status"], "PASS")
        self.assertIn("WARNING", g["detail"])

    def test_adv22_trailing_newline(self):
        self.assertTrue(V.validate(dict(F.OPPORTUNITY, opportunity_id="synth-water\n"), "opportunity"))
        self.assertTrue(V.validate(dict(F.OPPORTUNITY, cycle="2027\n"), "opportunity"))


class CommandLine(unittest.TestCase):
    def _run(self, script, *args):
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", script), *args],
                              capture_output=True, text=True)

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            ok = os.path.join(d, "ok.json")
            with open(ok, "w") as f:
                json.dump(F.BUNDLE_OK, f)
            self.assertEqual(self._run("sfi_gates.py", "--bundle", ok).returncode, 0)  # all 17 PASS (M04)
            bad = os.path.join(d, "bad.json")
            with open(bad, "w") as f:
                json.dump(F.variants()["open_critical"]["bundle"], f)
            self.assertEqual(self._run("sfi_gates.py", "--bundle", bad).returncode, 1)
            broken = os.path.join(d, "broken.json")
            with open(broken, "w") as f:
                f.write("{not json")
            self.assertEqual(self._run("sfi_gates.py", "--bundle", broken).returncode, 2)
            opp = os.path.join(d, "opp.json")
            with open(opp, "w") as f:
                json.dump(F.OPPORTUNITY, f)
            self.assertEqual(self._run("sfi_validate.py", "--contract", "opportunity", "--file", opp).returncode, 0)
            self.assertEqual(self._run("sfi_validate.py", "--contract", "eligibility", "--file", opp).returncode, 1)
            self.assertEqual(self._run("sfi_validate.py", "--contract", "nope", "--file", opp).returncode, 2)


if __name__ == "__main__":
    unittest.main()
