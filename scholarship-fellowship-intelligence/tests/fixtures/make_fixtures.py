#!/usr/bin/env python3
"""Build synthetic fixtures. Every person, programme and URL here is invented.

Programme URLs use the reserved domain example.org (RFC 2606). No real candidate data.
Run: python3 -I make_fixtures.py  (writes JSON files next to this script)
"""
import copy
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = "2026-12-10"


def prov(t="CANDIDATE_STATED", ref=None):
    p = {"source_type": t, "recorded_on": "2026-12-01"}
    if ref:
        p["source_ref"] = ref
    return p


PROFILE = {
    "schema_version": "1.0", "candidate_id": "synth-cand-01", "profile_version": 2,
    "updated_on": "2026-12-01",
    "consent": {"data_storage": True, "recorded_on": "2026-12-01"},
    "fields": {
        "full_name": {"value": "Tamsin Okoro-Lind", "sensitivity": "SENSITIVE", "provenance": prov()},
        "degree_1_subject": {"value": "Environmental Engineering", "sensitivity": "NORMAL",
                             "provenance": prov("CANDIDATE_DOCUMENT", "synthetic transcript")},
        "health_condition": {"value": "Type 1 diabetes", "sensitivity": "SPECIAL_CATEGORY", "provenance": prov()},
    },
    "goals": [{"horizon": "MEDIUM", "text": "Lead a regional water-quality programme", "recorded_on": "2026-12-01"}],
    "history": [{"field": "degree_1_subject", "old_value": "Civil Engineering", "changed_on": "2026-12-01",
                 "reason": "Candidate corrected the subject"}],
}

OPPORTUNITY = {
    "schema_version": "1.0", "opportunity_id": "synth-water-fellowship", "cycle": "2027",
    "name": "Synthetic Water Leaders Fellowship", "administering_body": "Example Foundation",
    "official_url": "https://example.org/water-fellowship", "checked_on": "2026-12-05",
    "window_status": "OPEN",
    "deadline": {"date": "2027-02-15", "time": "17:00", "timezone": "Europe/London"},
    "funding_class": "FULLY_FUNDED", "source_ids": ["SRC-SYN-01"],
}

ELIGIBILITY = {
    "schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
    "cycle": "2027", "assessed_on": "2026-12-06",
    "criteria": [
        {"criterion_id": "E1", "text": "Holds a first degree", "mandatory": True, "state": "PASS",
         "source_id": "SRC-SYN-01", "rule_layer": "FUNDER", "evidence_ids": ["ev-degree"]},
        {"criterion_id": "E2", "text": "Two years of work experience by the deadline", "mandatory": True,
         "state": "PASS", "source_id": "SRC-SYN-01", "rule_layer": "FUNDER", "evidence_ids": ["ev-work"]},
        {"criterion_id": "E3", "text": "Unconditional university offer", "mandatory": True, "state": "CONDITIONAL",
         "source_id": "SRC-SYN-01", "rule_layer": "FUNDER", "condition": "Unconditional offer from a listed university",
         "condition_due": "2027-07-01", "condition_source_id": "SRC-SYN-01"},
    ],
}

EVIDENCE = [
    {"schema_version": "1.0", "evidence_id": "ev-degree", "candidate_id": "synth-cand-01",
     "claim": "BEng Environmental Engineering, 2021", "state": "VERIFIED", "material": True,
     "support": "synthetic transcript", "set_by": "SFI", "recorded_on": "2026-12-01"},
    {"schema_version": "1.0", "evidence_id": "ev-work", "candidate_id": "synth-cand-01",
     "claim": "Water engineer at a municipal utility since 2022", "state": "CANDIDATE_CONFIRMED",
     "material": True, "set_by": "CANDIDATE", "recorded_on": "2026-12-01", "expires_on": "2027-12-01"},
    {"schema_version": "1.0", "evidence_id": "ev-award", "candidate_id": "synth-cand-01",
     "claim": "Won a regional innovation award", "state": "UNVERIFIED", "material": True,
     "set_by": "SFI", "recorded_on": "2026-12-01"},
]

ESSAY = ("I have spent three years testing water in small towns. I lead a team of four. "
         "I want to build a regional programme that shares results with residents.")

DISCLOSURE = "I used Claude to check spelling and grammar in my essay. I wrote all of the content myself."

DOCUMENTS = [{"document_id": "essay", "text": ESSAY}, {"document_id": "ai-disclosure", "text": DISCLOSURE}]

REVIEWERS = ("RV1", "RV2", "RV3", "RV4", "RV4b")

SOURCES = [
    {"schema_version": "1.0", "source_id": "SRC-SYN-01", "title": "Synthetic Water Leaders Fellowship official page",
     "url": "https://example.org/water-fellowship", "retrieved": "2026-12-05", "tier": 1,
     "method": "OPENED-FULL", "confidence": "HIGH"},
]

POLICY = {
    "schema_version": "1.0", "opportunity_id": "synth-water-fellowship", "cycle": "2027",
    "state": "CHECKED_RESTRICTED", "checked_on": "2026-12-05", "source_id": "SRC-SYN-01",
    "policy_quote": "You may use AI tools only to check spelling and grammar.", "disclosure_required": True,
    "actions": [{"action": "spelling and grammar", "permitted": "YES"},
                {"action": "drafting or rewriting", "permitted": "NO"},
                {"action": "coaching questions", "permitted": "UNCLEAR"}],
}

ASSIST_LOG = [
    {"schema_version": "1.0", "entry_id": "a-001", "candidate_id": "synth-cand-01", "document_id": "essay",
     "opportunity_id": "synth-water-fellowship", "cycle": "2027", "at": "2026-12-08T11:00:00Z", "tool": "Claude",
     "mode": "MINIMUM", "action": "spelling check", "policy_state_at_time": "CHECKED_RESTRICTED",
     "policy_action": "spelling and grammar"},
]

FINDINGS = [
    {"schema_version": "1.0", "finding_id": "f-001", "artifact_id": "synth-essay-1", "round": 1,
     "reviewer": "RV3", "isolation": "CONTEXT_ISOLATED_SAME_MODEL", "severity": "MEDIUM",
     "issue": "Impact is stated but not measured", "status": "OPEN"},
]

RUBRIC = {
    "schema_version": "1.0", "rubric_id": "synth-water-2027", "opportunity_id": "synth-water-fellowship",
    "cycle": "2027", "basis": "PROGRAMME_PUBLISHED", "source_id": "SRC-SYN-01", "checked_on": "2026-12-05",
    "criteria": [
        {"criterion_id": "leadership", "label": "Leadership", "verbatim": "Evidence of leadership.", "weight": 0.5,
         "minimum_score": 50},
        {"criterion_id": "impact", "label": "Impact", "verbatim": "Potential for impact.", "weight": 0.3},
        {"criterion_id": "fit", "label": "Programme fit", "verbatim": "Fit with the programme.", "weight": 0.2},
    ],
}

FIT = {
    "schema_version": "1.0", "candidate_id": "synth-cand-01", "opportunity_id": "synth-water-fellowship",
    "cycle": "2027", "rubric_id": "synth-water-2027", "assessed_on": TODAY,
    "scores": [
        {"criterion_id": "leadership", "score": 72, "observed_evidence": ["ev-work"], "judgment": "Leads a team of four."},
        {"criterion_id": "impact", "score": 65, "observed_evidence": ["ev-work"], "judgment": "Local impact, not yet measured."},
        {"criterion_id": "fit", "score": 80, "observed_evidence": [], "judgment": "Goals match the programme focus."},
    ],
    "total": 71.5, "band": "STRONG", "label": "Provisional fit score. Not a probability of acceptance.",
    "summary": "Strong on leadership; impact evidence is thin.",
}


def hashes(docs):
    return {x["document_id"]: hashlib.sha256(x["text"].encode("utf-8")).hexdigest() for x in docs}


def reports_for(findings, docs=DOCUMENTS, reviewers=REVIEWERS, rnd=1):
    """Synthetic raw reviewer reports that list each finding by id and record the documents they saw."""
    out = []
    for r in reviewers:
        own = [f for f in findings if f["reviewer"] == r and f["round"] == rnd]
        mine = [f["finding_id"] for f in own]
        text = json.dumps([{"finding_id": f["finding_id"], "severity": f["severity"], "quote": f.get("quote", f.get("location", "")),
                            "issue": f["issue"]} for f in own]) + "\nMost likely reason for rejection: none."
        rep = {"reviewer": r, "isolation": "CONTEXT_ISOLATED_SAME_MODEL", "completed_on": TODAY,
               "finding_ids": mine, "report_text": text, "documents_sha256": hashes(docs)}
        if rnd != 1:
            rep["round"] = rnd
        out.append(rep)
    return out


BUNDLE_OK = {
    "artifact_id": "synth-essay-1", "today": TODAY, "offline": False,
    "opportunity": OPPORTUNITY, "eligibility": ELIGIBILITY, "evidence": EVIDENCE,
    "claims": [{"document_id": "essay", "claim_text": "three years testing water", "evidence_id": "ev-work",
                "material": True, "central": True}],
    "documents": copy.deepcopy(DOCUMENTS),
    "word_checks": [{"document_id": "essay", "limit": 50, "unit": "words"}],
    "citation_scan": {"checked_on": TODAY, "by": "build agent"},
    "citations": [],
    "sources": SOURCES, "ai_use_policy": POLICY, "assistance_log": ASSIST_LOG,
    "findings": FINDINGS,
    "required_reviewers": list(REVIEWERS),
    "review_reports": reports_for(FINDINGS),
    "profile": PROFILE, "release_consent": [],
    "rubric": RUBRIC, "fit": FIT,
    "mandatory_items": [{"item_id": "Q1", "text": "Personal statement", "document_id": "essay"},
                        {"item_id": "Q2", "text": "AI-use declaration", "document_id": "ai-disclosure"}],
    "format_rules": [{"document_id": "essay", "rule": "no_links"}, {"document_id": "essay", "rule": "no_markdown"}],
    "disclosure": {"document_id": "ai-disclosure"},
}


def add_claims(b, *claims):
    """Add claims and put each claim_text into its document, so every claim quotes its document (G4, G6, G9)."""
    for c in claims:
        b["claims"].append(c)
        doc = next(x for x in b["documents"] if x["document_id"] == c["document_id"])
        if c["claim_text"] not in doc["text"]:
            doc["text"] += " " + c["claim_text"] + "."


def variants():
    """Bundles with one seeded defect each, and the gate that must catch it."""
    out = {}

    def v(name, gate, fn):
        b = copy.deepcopy(BUNDLE_OK)
        fn(b)
        b["review_reports"] = reports_for(b["findings"], b["documents"])  # keep reports linked and current
        out[name] = {"expect_fail": gate, "bundle": b}

    v("mandatory_fail", "G1", lambda b: b["eligibility"]["criteria"][0].update(state="FAIL"))
    v("mandatory_unknown", "G2", lambda b: b["eligibility"]["criteria"][1].update(
        state="UNKNOWN", question="Does the internship count as work experience?"))
    v("condition_due_before", "G2", lambda b: b["eligibility"]["criteria"][2].update(condition_due="2027-01-10"))
    v("stale_check", "G3", lambda b: b["opportunity"].update(checked_on="2026-10-01"))
    v("deadline_passed", "G3", lambda b: b.update(today="2027-03-01"))
    v("unverified_claim", "G4", lambda b: add_claims(b, 
        {"document_id": "essay", "claim_text": "won a regional award", "evidence_id": "ev-award", "material": True}))
    v("unlinked_claim", "G4", lambda b: add_claims(b, 
        {"document_id": "essay", "claim_text": "published in a journal", "evidence_id": "ev-missing", "material": True}))
    v("dead_citation", "G5", lambda b: b.update(citations=[{"citation": "Doe 2020", "resolved": False, "checked_on": TODAY}]))
    v("open_critical", "G7", lambda b: b["findings"].append(dict(FINDINGS[0], finding_id="f-002", severity="CRITICAL")))
    v("open_high", "G8", lambda b: b["findings"].append(dict(FINDINGS[0], finding_id="f-003", severity="HIGH")))
    v("over_limit", "G11", lambda b: b["word_checks"][0].update(limit=10))
    v("special_category_leak", "G14", lambda b: b["documents"][0].update(
        text=ESSAY + " Living with type 1 diabetes shaped me."))
    v("wont_fix_critical", "G7", lambda b: b["findings"].append(
        dict(FINDINGS[0], finding_id="f-004", severity="CRITICAL", status="FIXED", resolution="said fixed")) or
        b["findings"].append(dict(FINDINGS[0], finding_id="f-005", severity="CRITICAL", status="OPEN")))
    v("fraud_flag", "G3", lambda b: b["opportunity"].update(fraud_flags=["FEE_REQUIRED"]))
    v("snippet_only_source", "G3", lambda b: b["sources"][0].update(method="SEARCH-SNIPPET", confidence="MEDIUM"))
    v("material_downgrade", "G4", lambda b: add_claims(b, 
        {"document_id": "essay", "claim_text": "won a regional award", "evidence_id": "ev-award", "material": False}))
    v("draft_not_permitted", "G13", lambda b: b["assistance_log"].append(dict(
        ASSIST_LOG[0], entry_id="a-002", mode="DRAFT", action="rewrote paragraph 1", risk_acknowledged=True,
        policy_action="drafting or rewriting")))
    v("placeholder_unclosed", "G16", lambda b: b["documents"][0].update(text=ESSAY + " [EVIDENCE NEEDED: team size"))
    v("placeholder", "G16", lambda b: b["documents"][0].update(text=ESSAY + " [EVIDENCE NEEDED: team size]"))
    # M04: the six gates scripted in this milestone
    v("central_self_reported", "G6", lambda b: b["evidence"][1].update(state="SELF_REPORTED", expires_on=None)
      or b["evidence"][1].pop("expires_on"))
    v("numbers_disagree", "G9", lambda b: add_claims(b,
        {"document_id": "essay", "claim_text": "since 2022", "evidence_id": "ev-work", "material": True},
        {"document_id": "ai-disclosure", "claim_text": "since 2021", "evidence_id": "ev-work", "material": True}))
    v("mandatory_item_missing", "G10", lambda b: b["mandatory_items"].append(
        {"item_id": "Q3", "text": "Two-page CV", "document_id": "cv"}))
    v("link_not_allowed", "G12", lambda b: b["documents"][0].update(text=ESSAY + " See https://example.org/me."))
    v("approval_out_of_date", "G15", lambda b: b.update(candidate_approval={
        "approved_on": TODAY, "documents_sha256": dict(hashes(b["documents"]), essay="0" * 64)}))
    v("disclosure_misses_tool", "G17", lambda b: b["assistance_log"].append(dict(
        ASSIST_LOG[0], entry_id="a-003", tool="GrammarBot")))
    return out


def main():
    with open(os.path.join(HERE, "bundle_ok.json"), "w") as f:
        json.dump(BUNDLE_OK, f, indent=1)
    with open(os.path.join(HERE, "seeded_defects.json"), "w") as f:
        json.dump(variants(), f, indent=1)
    print("wrote bundle_ok.json and seeded_defects.json")


if __name__ == "__main__":
    main()
