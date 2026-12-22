#!/usr/bin/env python3
"""Run SFI's deterministic release gates on a bundle of records.

Usage:
  python3 -I sfi_gates.py --bundle bundle.json [--out gate-report.json] [--format text|json]

The bundle is one JSON object. Only these keys are accepted; any other key is an error.
  artifact_id        str (required)
  today              YYYY-MM-DD (required: the script never guesses the date)
  offline            bool (required)
  submission_date    YYYY-MM-DD, optional (defaults to the opportunity deadline)
  opportunity        opportunity record
  sources            [source-entry]  the sources named in opportunity.source_ids
  eligibility        eligibility record
  evidence           [evidence-entry]
  claims             [{document_id, claim_text, evidence_id, material: bool, central: bool (optional)}]
  documents          [{document_id, text}]  ids unique, text non-empty
  word_checks        [{document_id, limit, unit: words|characters|characters_no_spaces}]
  citation_scan      {checked_on, by}  required before G5 can PASS
  citations          [{citation, resolved: bool, checked_on}]
  findings           [review-finding]
  required_reviewers exactly RV1 RV2 RV3 RV4 RV4b (default) or P1..P10 (full audit) (M04)
  review_reports     [{reviewer, isolation, completed_on, finding_ids: [str], report_text,
                       round (optional, default 1), documents_sha256 {document_id: sha256}}]
                     the raw output of each reviewer. Every finding must be listed by its reviewer
                     and its id must appear in that reviewer's report_text (M03; replaces
                     reviews_completed). The report's SHA-256 goes into the gate report.
                     G7/G8 read the latest round: every required reviewer must report in it, and
                     its documents_sha256 must match the current documents (M04).
  rubric             rubric record   } if fit is given, rubric is required and the fit total,
  fit                fit-result      } band and below_minimum are re-computed (sfi_fit.py)
  ai_use_policy      ai-use-policy record
  assistance_log     [assistance-log-entry]
  profile            candidate-profile
  release_consent    [field names the candidate agreed may appear in documents]
  mandatory_items    [{item_id, text, document_id}]  the programme's mandatory questions and items (G10)
  format_rules       [{document_id, rule, value}]  rule: no_links | no_markdown | must_contain |
                     must_not_contain | max_lines (value: str, or int for max_lines) (G12)
  disclosure         {document_id}  the document holding the AI-use disclosure statement (G17)
  candidate_approval {approved_on, documents_sha256}  recorded by the candidate, never by SFI (G15)

Every record is validated against its contract, and records must agree on candidate,
opportunity, cycle and artifact. Invalid input stops the run.

All 17 gates run here (M04). G4 G5 G6 G9 G10 G12 G13 G14 run their script part only; each detail
line says what review must still check. HOLD means the release label is HOLD, never READY.

  python3 -I sfi_gates.py --hash-documents bundle.json
prints the SHA-256 of each document, for review_reports[].documents_sha256 and candidate_approval.

The gate report carries engine_version and input_sha256 (SHA-256 of the canonical bundle).
  python3 -I sfi_gates.py --bundle bundle.json --verify gate-report.json
re-runs the gates and exits 0 only if the stored report is exactly what this engine produces.
Accept READY only from a report that passes --verify against the stored bundle.

Exit codes: 0 all gates PASS, 1 any FAIL, 3 any HOLD or NOT_RUN and no FAIL, 2 bad input.
With --verify: 0 report matches, 1 report differs, 2 bad input, 4 made by another engine version (re-run).
Standard library only. No network.
"""
import argparse
import bisect
import datetime as dt
import hashlib
import json
import os
import re
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfi_validate as V  # noqa: E402
import sfi_citations as C  # noqa: E402
import sfi_fit  # noqa: E402
import sfi_profile as PR  # noqa: E402

ENGINE_VERSION = "sfi_gates 1.14.0"
ISOLATION = {"CONTEXT_ISOLATED_SAME_MODEL", "DIFFERENT_MODEL", "NOT_ISOLATED"}

# Proposed design values (A-16), not sourced. FIAS used 30 days and 7 days.
MAX_CHECK_AGE_DAYS = 30
NEAR_DEADLINE_DAYS = 14
NEAR_DEADLINE_MAX_AGE = 7

# FR-G4: any form of the placeholder blocks release, closed or not.
# M07 slice P4, ADV-M07-09: a bracket that is only a note that a part is not written yet ("[I have not written this
# part yet.]", "[I haven't written this yet]", "[TO DO: methods]", "[Placeholder]") counts too. A bracket right after a
# quotation mark is an editorial insertion in a quote, and "to be completed in 2028" is a fact, so neither counts.
_NOTE = (r"(?:not\s+(?:yet\s+)?(?:written|drafted|done|finished)|(?:haven'?t|have\s+not|hasn'?t|has\s+not)\s+(?:yet\s+)?(?:been\s+)?"
         r"(?:written|drafted|done|finished|added)|to\s+be\s+(?:written|drafted|added|done)|write\s+(?:this\s+)?later"
         r"|to\s+come|coming\s+soon|still\s+(?:need|have|to)\s+(?:to\s+)?(?:write|add|do|draft)|to\s*-?\s*do\b"
         r"|placeholder|pending|unfinished)")
PLACEHOLDER = re.compile(r"EVIDENCE[\W_]*NEEDED|\[\s*(TODO|TBC|TBD|INSERT|ADD|FILL)\b[^\]]*\]|\bXX+\b"
                         r"|\[[^\]\n\"]{0,60}?" + _NOTE + r"[^\]\n\"]{0,60}\]", re.I)
_TODO_BRACKET = re.compile(r"\[\s*(?:TODO|TBC|TBD|INSERT|ADD|FILL)\b", re.I)
_QUOTED = re.compile(r'"[^"\n]{1,300}"')


def _placeholder_scan(text):
    """Return (hits, quoted). hits block release. quoted are bracketed notes inside a pair of double quotes: they
    may be editorial insertions in a real quotation (RV8-04, ADV-M07-09) or a note in a working title (RV9-01), so
    G16 holds them for review instead of passing them. The exemption needs an even number of straight quotes on the
    line, so one stray quote or inch mark never pairs with a later one (RV9-01). A quotation that is only the note,
    with or without punctuation, is not exempt (RV9-10). Single quotes give no exemption: when unsure, report."""
    t = INVISIBLE.sub("", _norm(text.translate(FOLD)))  # fold first: NFKC turns U+00B4 into a space and an accent
    spans = [m.span() for m in _QUOTED.finditer(t)]
    starts = [s for s, _ in spans]
    hits, quoted, even = [], [], {}
    for m in PLACEHOLDER.finditer(t):
        if m.group(0).startswith("[") and not _TODO_BRACKET.match(m.group(0)):
            k = bisect.bisect_left(starts, m.start()) - 1  # last span that starts before the match (RV9-11)
            if k >= 0 and m.end() <= spans[k][1]:
                ls = t.rfind("\n", 0, spans[k][0]) + 1
                if ls not in even:  # one count per line, not one per note (RV9-11)
                    le = t.find("\n", ls)
                    even[ls] = t[ls:(len(t) if le < 0 else le)].count('"') % 2 == 0
                inner = t[spans[k][0] + 1:spans[k][1] - 1]
                if even[ls] and re.sub(r"[\W_]+", "", inner) != re.sub(r"[\W_]+", "", m.group(0)):
                    quoted.append(m.group(0))
                    continue
        hits.append(m.group(0))
    return hits, quoted


def placeholders(text):
    """Placeholder matches that block release (G16). See _placeholder_scan."""
    return _placeholder_scan(text)[0]


def quoted_notes(text):
    """Bracketed notes inside a quotation that G16 holds for review (RV9-01)."""
    return _placeholder_scan(text)[1]


INVISIBLE = re.compile("[\\u200b-\\u200f\\u2060-\\u2064\\u2066-\\u2069\\u202a-\\u202e\\u034f\\u180e\\ufeff\\u00ad\\U000e0000-\\U000e007f]")
# RR-08: punctuation look-alikes folded before quote matching.
FOLD = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'", "\u02bc": "'", "\u0060": "'", "\u00b4": "'",
                      "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
                      "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-"})

# M04 decision D1: the default review is four roles plus a second pass; P1..P10 is the full audit.
REVIEWER_SETS = {"roles": {"RV1", "RV2", "RV3", "RV4", "RV4b"},
                 "full audit": {f"P{i}" for i in range(1, 11)}}
FORMAT_RULES = {"no_links", "no_markdown", "must_contain", "must_not_contain", "max_lines"}
STRONG = {"VERIFIED", "CANDIDATE_CONFIRMED"}
NUMBER = re.compile(r"(?<![\w.])(?<![A-Za-z]-)\d+(?:[.,]\d+)*")
# G12 (RR-06, RR-11): sure matches give FAIL; heuristic matches give HOLD so review decides.
# RR6-16: a domain with a path is a sure link only when its ending is lower case; a mixed-case one
# ("B.Sc/BEng", "St.Andrews/Edinburgh") gives HOLD.
LINK = re.compile(r"(?i:https?://|www\.|mailto:)|(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b")
# ADV-M06-18, RR7-07/-10 (M07): labels and endings may be non-ASCII (bücher.de/x, пример.рф/x). A domain with a path is
# a sure link when its ending is lower case and not a file or code ending (node.js/express is not, RR7-16).
DOMAIN_PATH = re.compile(r"(?<![\w@." + C.MARKS + r"-])" + C.LABEL + r"(?:\." + C.LABEL + r")*\." + C.ENDING + r"/[\w~%-]")
DOMAIN = re.compile(r"(?<![\w@." + C.MARKS + r"-])" + C.LABEL + r"(?:\." + C.LABEL + r")*\." + C.ENDING + r"(?![\w-])")
# RR7-09/-10 (M07): an IPv4 address is a sure link with a port, or with a path that starts with a letter; any other
# IPv4 form gives HOLD when one part is 100 or more ("Apply at 203.0.113.5"), so "sections 2.1.3.4/2.1.3.5" passes
IPV4 = re.compile(r"(?<![\w.])((?:\d{1,3}\.){3}\d{1,3})(?![\d]|\.\d)(:\d{1,5})?(/\S?)?")
FILE_EXT = C.FILE_EXT


def _link_sure(t):
    m = LINK.search(t)
    if m:
        return m.group(0)
    for m in DOMAIN_PATH.finditer(t):
        if C.host_ending_ok(m.group(1)):
            return m.group(0)
    for m in IPV4.finditer(t):
        parts = [int(x) for x in m.group(1).split(".")]
        if all(x <= 255 for x in parts) and (m.group(2) or (m.group(3) and m.group(3)[1:2].isalpha())):
            return m.group(0)
    return None


def _link_maybe(t):
    """A bare domain with a lower-case ending (not a file name), a domain with a path whatever its case, or an IPv4
    address with a part of 100 or more. A capitalised ending after a full stop is the usual missing-space typo
    ("end.Co"), and an all-capitals name (GOV.UK) is prose."""
    for rx in (DOMAIN_PATH, DOMAIN):
        for m in rx.finditer(t):
            end = m.group(1)
            if rx is DOMAIN_PATH or C.host_ending_ok(end):
                return m.group(0)
    for m in IPV4.finditer(t):
        parts = [int(x) for x in m.group(1).split(".")]
        if all(x <= 255 for x in parts) and (m.group(2) or max(parts) >= 100):
            return m.group(0)
    return None


# RR6-15: fenced code and a table divider line with no leading pipe are sure markdown; _italic_ may be.
MARKDOWN = re.compile(r"(?m)^\s{0,3}(#{1,6}\s|[-*+]\s|>\s|\||```|~~~)|\*\*[^*]+\*\*|__[^_]+__|\[[^\]]+\]\([^)]+\)"
                      r"|`[^`\n]+`|^(?=[^\n]*\|)(?=[^\n]*-)[ \t|:-]+$")
MARKDOWN_MAYBE = re.compile(r"(?m)^\s{0,3}\d+[.)]\s|(?<![*\w])\*[^*\s][^*\n]*\*(?![*\w])"
                            r"|^\s{0,3}(?:={3,}|-{3,})\s*$|~~[^~\n]+~~"  # setext underline, strikethrough
                            r"|(?<!\w)_[^_\s][^_\n]*_(?!\w)")

KEYS = {
    "artifact_id", "today", "offline", "submission_date", "opportunity", "sources", "eligibility",
    "evidence", "claims", "documents", "word_checks", "citation_scan", "citations", "findings",
    "required_reviewers", "review_reports", "ai_use_policy", "assistance_log", "profile",
    "release_consent", "rubric", "fit", "mandatory_items", "format_rules", "disclosure",
    "candidate_approval",
}
SINGLE = {"opportunity": "opportunity", "eligibility": "eligibility", "profile": "candidate-profile",
          "ai_use_policy": "ai-use-policy", "rubric": "rubric", "fit": "fit-result"}
LISTS = {"evidence": "evidence-entry", "findings": "review-finding", "sources": "source-entry",
         "assistance_log": "assistance-log-entry"}


def d(s):
    return dt.date.fromisoformat(s)


def result(gate, status, detail):
    return {"gate": gate, "status": status, "detail": detail}


def _is_str(v):
    return isinstance(v, str) and v.strip() != ""


def _items(b, key, fields, errs, optional=None):
    """Check a list of plain objects with required, typed fields (and optional typed fields)."""
    optional = optional or {}
    v = b.get(key)
    if v is None:
        return
    if not isinstance(v, list):
        errs.append(f"bundle.{key}: must be a list")
        return
    for i, it in enumerate(v):
        if not isinstance(it, dict):
            errs.append(f"bundle.{key}[{i}]: must be an object")
            continue
        extra = set(it) - set(fields) - set(optional)
        if extra:
            errs.append(f"bundle.{key}[{i}]: unknown field(s) {sorted(extra)}")
        for f, check in optional.items():
            if f in it and not check(it[f]):
                errs.append(f"bundle.{key}[{i}].{f}: wrong type or value")
        for f, check in fields.items():
            if f not in it:
                errs.append(f"bundle.{key}[{i}].{f}: required")
            elif not check(it[f]):
                errs.append(f"bundle.{key}[{i}].{f}: wrong type or value")


def validate_bundle(b):
    errs = []
    if not isinstance(b, dict):
        return ["bundle must be a JSON object"]
    for k in sorted(set(b) - KEYS):
        if k == "reviews_completed":
            errs.append("bundle.reviews_completed: replaced in M03 by review_reports (raw reviewer output)")
        else:
            errs.append(f"bundle.{k}: unknown key (check spelling)")
    if not _is_str(b.get("artifact_id")):
        errs.append("bundle.artifact_id: required non-empty string")
    if not (isinstance(b.get("today"), str) and V._valid_date(b["today"])):
        errs.append("bundle.today: required, YYYY-MM-DD")
    if not isinstance(b.get("offline"), bool):
        errs.append("bundle.offline: required, true or false")
    if "submission_date" in b and not (isinstance(b["submission_date"], str) and V._valid_date(b["submission_date"])):
        errs.append("bundle.submission_date: must be YYYY-MM-DD")
    for k, c in SINGLE.items():
        if k in b:
            errs += [f"bundle.{k}: {e}" for e in V.validate(b[k], c)]
    for k, c in LISTS.items():
        if k in b:
            if not isinstance(b[k], list):
                errs.append(f"bundle.{k}: must be a list")
                continue
            for i, rec in enumerate(b[k]):
                errs += [f"bundle.{k}[{i}]: {e}" for e in V.validate(rec, c)]
    for k in ("required_reviewers", "release_consent"):
        if k in b and not (isinstance(b[k], list) and all(_is_str(x) for x in b[k])):
            errs.append(f"bundle.{k}: must be a list of non-empty strings")
    date_ok = lambda x: isinstance(x, str) and V._valid_date(x)  # noqa: E731
    _items(b, "documents", {"document_id": _is_str, "text": _is_str}, errs)
    _items(b, "claims", {"document_id": _is_str, "claim_text": _is_str, "evidence_id": _is_str,
                         "material": lambda x: isinstance(x, bool)}, errs,
           optional={"central": lambda x: isinstance(x, bool)})
    _items(b, "word_checks", {"document_id": _is_str,
                              "limit": lambda x: isinstance(x, int) and not isinstance(x, bool) and x > 0,
                              "unit": lambda x: x in ("words", "characters", "characters_no_spaces")}, errs)
    _items(b, "citations", {"citation": _is_str, "resolved": lambda x: isinstance(x, bool),
                            "checked_on": date_ok}, errs)
    _items(b, "review_reports", {"reviewer": _is_str, "isolation": lambda x: x in ISOLATION,
                                 "completed_on": date_ok,
                                 "finding_ids": lambda x: isinstance(x, list) and all(_is_str(i) for i in x),
                                 "report_text": _is_str}, errs,
           optional={"round": lambda x: isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 3,
                     "documents_sha256": _is_hash_map})
    _items(b, "mandatory_items", {"item_id": _is_str, "text": _is_str, "document_id": _is_str}, errs)
    _items(b, "format_rules", {"document_id": _is_str, "rule": lambda x: x in FORMAT_RULES}, errs,
           optional={"value": lambda x: _is_str(x) or (isinstance(x, int) and not isinstance(x, bool) and x > 0)})
    for i, r in enumerate(b.get("format_rules") or []):
        if isinstance(r, dict) and r.get("rule") in FORMAT_RULES:
            want_int = r["rule"] == "max_lines"
            v = r.get("value")
            if r["rule"] in ("no_links", "no_markdown"):
                if "value" in r:
                    errs.append(f"bundle.format_rules[{i}]: {r['rule']} takes no value")
            elif want_int != (isinstance(v, int) and not isinstance(v, bool)) or v is None:
                errs.append(f"bundle.format_rules[{i}]: {r['rule']} needs a {'positive integer' if want_int else 'text'} value")
    dis = b.get("disclosure")
    if dis is not None and not (isinstance(dis, dict) and set(dis) == {"document_id"} and _is_str(dis["document_id"])):
        errs.append("bundle.disclosure: must be {document_id: str}")
    ap = b.get("candidate_approval")
    if ap is not None and not (isinstance(ap, dict) and set(ap) == {"approved_on", "documents_sha256"}
                               and date_ok(ap.get("approved_on")) and _is_hash_map(ap.get("documents_sha256"))):
        errs.append("bundle.candidate_approval: must be {approved_on: YYYY-MM-DD, documents_sha256: {document_id: sha256}}")
    cs = b.get("citation_scan")
    if cs is not None and not (isinstance(cs, dict) and set(cs) == {"checked_on", "by"}
                               and date_ok(cs.get("checked_on")) and _is_str(cs.get("by"))):
        errs.append("bundle.citation_scan: must be {checked_on: YYYY-MM-DD, by: str}")
    if errs:
        return errs
    # Identity: every record must belong to the same candidate, opportunity, cycle and artifact (FR-B3).
    docs = b.get("documents", [])
    ids = [x["document_id"] for x in docs]
    if len(ids) != len(set(ids)):
        errs.append("bundle.documents: document_id values must be unique")
    req = set(b.get("required_reviewers", []))
    if "required_reviewers" in b and req not in REVIEWER_SETS.values():
        errs.append("bundle.required_reviewers: must be exactly RV1, RV2, RV3, RV4, RV4b (default) "
                    "or P1 to P10 (full audit) (M04 decision D1)")
    for i, r in enumerate(b.get("review_reports", [])):
        if req and r["reviewer"] not in req:
            errs.append(f"bundle.review_reports[{i}]: reviewer {r['reviewer']!r} is not in required_reviewers")
    for i, f in enumerate(b.get("findings", [])):
        if f["isolation"] != "SCRIPT" and req and f["reviewer"] not in req:
            errs.append(f"bundle.findings[{i}]: reviewer {f['reviewer']!r} is not in required_reviewers")
        if "rechecked_in_round" in f and f["rechecked_in_round"] <= f["round"]:
            errs.append(f"bundle.findings[{i}]: rechecked_in_round must be later than round")
    ap = b.get("candidate_approval")
    if ap and ap["approved_on"] > b["today"]:
        errs.append("bundle.candidate_approval: approved_on is after today")
    dis = b.get("disclosure")
    if dis and dis["document_id"] not in ids:
        errs.append("bundle.disclosure: document_id is not in documents")
    op = b.get("opportunity")
    key = (op["opportunity_id"], op["cycle"]) if op else None
    for name in ("eligibility", "ai_use_policy"):
        r = b.get(name)
        if r and key and (r["opportunity_id"], r["cycle"]) != key:
            errs.append(f"bundle.{name}: opportunity or cycle does not match bundle.opportunity")
    for i, r in enumerate(b.get("assistance_log", [])):
        if key and (r["opportunity_id"], r["cycle"]) != key:
            errs.append(f"bundle.assistance_log[{i}]: opportunity or cycle does not match")
    cands = set()
    for name in ("profile", "eligibility"):
        if b.get(name):
            cands.add(b[name]["candidate_id"])
    for name in ("evidence", "assistance_log"):
        cands |= {r["candidate_id"] for r in b.get(name, [])}
    if len(cands) > 1:
        errs.append(f"bundle: records belong to more than one candidate: {sorted(cands)}")
    for i, f in enumerate(b.get("findings", [])):
        if f["artifact_id"] != b["artifact_id"]:
            errs.append(f"bundle.findings[{i}]: artifact_id does not match bundle.artifact_id")
    errs += _check_review_links(b)
    errs += _check_fit(b, key, cands)
    if op and b.get("sources") is not None:
        have = {s["source_id"] for s in b["sources"]}
        missing = [s for s in op["source_ids"] if s not in have]
        if missing:
            errs.append(f"bundle.sources: missing entries for {missing}")
    return errs


SEV_RANK = {"ADVISORY": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
SCRIPT_REVIEWERS = {"sfi_gates", "sfi_page", "sfi_validate", "sfi_fit", "sfi_dates", "sfi_store"}


def parse_report(text):
    """Finding id -> severity from a structured reviewer report (a JSON list of findings, or an object
    with a "findings" list, optionally followed by free text). None if the report is not structured."""
    items = parse_items(text)
    return None if items is None else {k: str(v.get("severity", "")).upper() for k, v in items.items()}


def parse_items(text):
    """Finding id -> the reviewer's own finding object, or None if the report is not structured."""
    start = min([i for i in (text.find("["), text.find("{")) if i >= 0], default=-1)
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    items = obj.get("findings") if isinstance(obj, dict) else obj
    if not isinstance(items, list) or not all(isinstance(x, dict) and "finding_id" in x for x in items):
        return None
    return {str(x["finding_id"]): x for x in items}


def _raw_id(fid, rnd):
    """Reviewers in a later round reuse their brief's ids, so the recorder stores them as r<round>-<id>."""
    pre = f"r{rnd}-"
    return fid[len(pre):] if rnd > 1 and fid.startswith(pre) else fid


def _mentions(fid, text):
    return re.search(r"(?<![\w-])" + re.escape(fid) + r"(?![\w-])", text) is not None


def _check_review_links(b):
    """Tie findings to raw reviewer output. A finding listed in a report cannot be dropped, and with a
    structured report (JSON findings) a finding cannot be left out or have its severity lowered."""
    errs = []
    reports = b.get("review_reports", [])
    by_name = {}
    for r in reports:
        k = (r["reviewer"], r.get("round", 1))
        if k in by_name:
            errs.append(f"bundle.review_reports: reviewer {r['reviewer']!r} appears twice in round {k[1]}")
        by_name[k] = r
    findings = b.get("findings", [])
    fids = [f["finding_id"] for f in findings]
    if len(fids) != len(set(fids)):
        errs.append("bundle.findings: finding_id values must be unique")
    known = {f["finding_id"]: f for f in findings}
    for f in findings:
        if f["isolation"] == "SCRIPT":  # produced by a script, not a reviewer: no raw report to link
            if f["reviewer"] not in SCRIPT_REVIEWERS:
                errs.append(f"finding {f['finding_id']}: isolation SCRIPT needs a script reviewer "
                            f"({', '.join(sorted(SCRIPT_REVIEWERS))}), not {f['reviewer']!r}")
            continue
        r = by_name.get((f["reviewer"], f["round"]))
        if r is None:
            if reports:
                errs.append(f"finding {f['finding_id']}: reviewer {f['reviewer']!r} has no review report "
                            f"for round {f['round']}")
            continue
        if f["finding_id"] not in r["finding_ids"]:
            errs.append(f"finding {f['finding_id']}: not listed in {f['reviewer']}'s report")
        if f["isolation"] != r["isolation"]:
            errs.append(f"finding {f['finding_id']}: isolation label differs from its report")
    for r in reports:
        for fid in r["finding_ids"]:
            if fid not in known:
                errs.append(f"review report {r['reviewer']}: lists {fid}, which is missing from findings (dropped?)")
            elif known[fid]["reviewer"] != r["reviewer"]:
                errs.append(f"review report {r['reviewer']}: lists {fid}, which belongs to another reviewer")
            elif known[fid]["round"] != r.get("round", 1):
                errs.append(f"review report {r['reviewer']}: lists {fid}, which is recorded in another round")
            if not _mentions(_raw_id(fid, r.get("round", 1)), r["report_text"]):
                errs.append(f"review report {r['reviewer']}: {fid} does not appear in the raw report text")
        parsed = parse_report(r["report_text"])
        if parsed is not None:
            rnd = r.get("round", 1)
            items = parse_items(r["report_text"])
            for fid in r["finding_ids"]:
                raw = _raw_id(fid, rnd)
                if raw not in parsed and fid not in parsed:
                    # RR-04: a finding outside the JSON would escape the severity check.
                    errs.append(f"review report {r['reviewer']}: {fid} is listed but is not in the report's JSON "
                                "findings. Record only findings the reviewer gave in JSON")
                    continue
                rq = (items.get(raw) or items.get(fid) or {}).get("quote")
                fq = known.get(fid, {}).get("quote")
                if isinstance(rq, str) and rq.strip() and fq is not None and _quote_key(rq) != _quote_key(fq):
                    # RR-07: the recorded quote must be the reviewer's quote.
                    errs.append(f"finding {fid}: quote differs from the raw report. Keep the reviewer's quote")
            for raw, sev in parsed.items():
                pid = f"r{rnd}-{raw}" if rnd > 1 and f"r{rnd}-{raw}" in r["finding_ids"] else raw
                if pid not in r["finding_ids"]:
                    errs.append(f"review report {r['reviewer']}: raw report has {pid}, which was not recorded (dropped?)")
                elif pid in known and SEV_RANK.get(known[pid]["severity"], 0) < SEV_RANK.get(sev, 0):
                    errs.append(f"finding {pid}: severity lowered from {sev} to {known[pid]['severity']}. "
                                "Keep the reviewer's severity")
        if r["completed_on"] > b["today"]:
            errs.append(f"review report {r['reviewer']}: completed_on is after today")
    return errs


def _is_hash_map(x):
    return isinstance(x, dict) and bool(x) and all(_is_str(k) and isinstance(v, str)
                                                   and re.fullmatch(r"[0-9a-f]{64}", v) for k, v in x.items())


def doc_hashes(b):
    return {x["document_id"]: hashlib.sha256(x["text"].encode("utf-8")).hexdigest() for x in b.get("documents", [])}


def _hash_diff(seen, current):
    """Documents whose text differs from what was seen, or that were not seen at all."""
    return sorted(k for k in current if seen.get(k) != current[k])


def _check_fit(b, key, cands):
    fit, rub = b.get("fit"), b.get("rubric")
    if fit is None:
        return []
    if rub is None:
        return ["bundle.fit: needs bundle.rubric so the total can be re-computed"]
    errs = []
    if key and (fit["opportunity_id"], fit["cycle"]) != key:
        errs.append("bundle.fit: opportunity or cycle does not match bundle.opportunity")
    if key and rub.get("basis") != "GENERIC_DEFAULT" and rub.get("opportunity_id") is not None \
            and (rub.get("opportunity_id"), rub.get("cycle")) != key:
        errs.append("bundle.rubric: opportunity or cycle does not match bundle.opportunity")
    if cands and fit["candidate_id"] not in cands:
        errs.append("bundle.fit: belongs to another candidate")
    try:
        errs += [f"bundle.fit: {p}" for p in sfi_fit.check(rub, fit)]
    except sfi_fit.FitError as exc:
        errs.append(f"bundle.fit: {exc}")
    return errs


def g1(b):
    el = b.get("eligibility")
    if not el:
        return result("G1", "HOLD", "No eligibility record")
    fails = [c["criterion_id"] for c in el["criteria"] if c["mandatory"] and c["state"] == "FAIL"]
    if fails:
        return result("G1", "FAIL", "Mandatory criteria failed: " + ", ".join(fails))
    return result("G1", "PASS", "No mandatory criterion is FAIL")


def g2(b):
    el = b.get("eligibility")
    if not el:
        return result("G2", "HOLD", "No eligibility record")
    sub = b.get("submission_date") or (b.get("opportunity") or {}).get("deadline", {}).get("date")
    unknown = [c["criterion_id"] for c in el["criteria"] if c["mandatory"] and c["state"] == "UNKNOWN"]
    if unknown:
        return result("G2", "FAIL", "Mandatory criteria UNKNOWN: " + ", ".join(unknown))
    conds = [c for c in el["criteria"] if c["mandatory"] and c["state"] == "CONDITIONAL"]
    if conds and not sub:
        return result("G2", "HOLD", "CONDITIONAL criteria present, but no submission date or deadline")
    before = [c["criterion_id"] for c in conds if d(c["condition_due"]) <= d(sub)]
    after = [c["criterion_id"] for c in conds if d(c["condition_due"]) > d(sub)]
    if before:
        return result("G2", "FAIL", "Conditions due by submission are not yet met: " + ", ".join(before))
    if after:
        return result("G2", "PASS", "WARNING tracked conditions due after submission: " + ", ".join(after))
    return result("G2", "PASS", "No unresolved mandatory uncertainty")


def g3(b):
    op = b.get("opportunity")
    if b["offline"]:
        # M07 slice P4, ADV-M07-12: being offline does not hide what is already known to be wrong: fraud flags, a
        # future or too-old check date, a closed window or a passed deadline
        if op and op.get("fraud_flags"):
            return result("G3", "FAIL", "Fraud flags raised: " + ", ".join(op["fraud_flags"]) + " (FR-B7)")
        try:
            today = d(b["today"])
            age = (today - d(op["checked_on"])).days if op else None
            dl = (op.get("deadline") or {}).get("date") if op else None
            left = (d(dl) - today).days if dl else None
        except (KeyError, TypeError, ValueError, AttributeError):
            age = left = None
        if age is not None and age < 0:
            return result("G3", "FAIL", f"checked_on {op['checked_on']} is after today {b['today']}")
        if age is not None and age > MAX_CHECK_AGE_DAYS:
            return result("G3", "FAIL", f"Last checked {age} days ago; limit is {MAX_CHECK_AGE_DAYS} days. Offline, "
                          "so it cannot be re-checked now")
        if left is not None and left < 0:
            return result("G3", "FAIL", f"Deadline {dl} has passed")
        if op and op.get("window_status") not in (None, "OPEN", "UPCOMING"):
            return result("G3", "FAIL", f"Window status is {op['window_status']}, not OPEN or UPCOMING")
        return result("G3", "HOLD", "Offline: current cycle cannot be verified")
    if not op:
        return result("G3", "HOLD", "No opportunity record")
    if op.get("fraud_flags"):
        return result("G3", "FAIL", "Fraud flags raised: " + ", ".join(op["fraud_flags"]) + " (FR-B7)")
    srcs = b.get("sources")
    if srcs is None:
        return result("G3", "HOLD", "No source entries supplied for the opportunity")
    official = [s for s in srcs if s["source_id"] in op["source_ids"]
                and s["tier"] <= 2 and s["method"] != "SEARCH-SNIPPET" and s["url"].startswith("https://")]
    if not official:
        return result("G3", "FAIL", "No official source (tier 1-2, opened, https) backs this opportunity (FR-B2)")
    today = d(b["today"])
    age = (today - d(op["checked_on"])).days
    if age < 0:
        return result("G3", "FAIL", f"checked_on {op['checked_on']} is after today {b['today']}")
    if op["window_status"] == "UPCOMING":
        return result("G3", "HOLD", "Window is UPCOMING: not open yet. Re-check when it opens")
    if op["window_status"] != "OPEN":
        return result("G3", "FAIL", f"Window status is {op['window_status']}, not OPEN or UPCOMING")
    limit = MAX_CHECK_AGE_DAYS
    dl = op.get("deadline", {}).get("date")
    if dl:
        days_left = (d(dl) - today).days
        if days_left < 0:
            return result("G3", "FAIL", f"Deadline {dl} has passed")
        if days_left == 0:
            return result("G3", "HOLD", "Deadline is today; the time of day must be checked by hand")
        if days_left <= NEAR_DEADLINE_DAYS:
            limit = NEAR_DEADLINE_MAX_AGE
    if age > limit:
        return result("G3", "FAIL", f"Last checked {age} days ago; limit is {limit} days")
    return result("G3", "PASS", f"Cycle {op['cycle']} checked {age} day(s) ago (limit {limit})")


def g4(b):
    claims = b.get("claims")
    docs = b.get("documents", [])
    if claims is None or (not claims and docs):
        return result("G4", "HOLD", "No claim list for the documents supplied")
    ledger = {e["evidence_id"]: e for e in b.get("evidence", [])}
    today = d(b["today"])
    problems, warnings = [], []
    for c in claims:
        ev = ledger.get(c["evidence_id"])
        label = c["claim_text"][:60]
        if ev is None:
            problems.append(f"no ledger entry for {label!r}")
            continue
        st = ev["state"]
        material = ev["material"] or c["material"]   # the ledger cannot be downgraded by the claim list
        if st == "CONTRADICTED" or (material and st in ("UNVERIFIED", "OUTDATED")):
            problems.append(f"{label!r} rests on {st} evidence")
        elif st == "CANDIDATE_CONFIRMED" and d(ev["expires_on"]) < today:
            problems.append(f"{label!r} confirmation expired on {ev['expires_on']}")
        elif material and st == "SELF_REPORTED":
            warnings.append(f"MEDIUM confirm before release: {label!r} is SELF_REPORTED")
        elif not material and st in ("UNVERIFIED", "OUTDATED"):
            warnings.append(f"{'MEDIUM' if st == 'UNVERIFIED' else 'LOW'}: minor claim {label!r} is {st}")
    if problems:
        return result("G4", "FAIL", "; ".join(problems) + _quote_note(b))
    held = _quote_hold(b, "G4")
    if held:
        return held
    note = f"{len(claims)} claim(s) linked to allowed evidence (script part; review still needed)"
    return result("G4", "PASS", note + ("" if not warnings else ". WARNING " + "; ".join(warnings)))


def g5(b):
    if b["offline"]:
        return result("G5", "HOLD", "Offline: citations cannot be checked")
    if b.get("citation_scan") is None:
        return result("G5", "HOLD", "No record that the documents were scanned for citations")
    bad = [c["citation"] for c in b.get("citations", []) if not c["resolved"]]
    if bad:
        return result("G5", "FAIL", "Citations that did not resolve: " + "; ".join(bad))
    # M06 CC-110: every DOI and link in the documents needs a check result, whoever made the scan.
    listed = set()
    for c in b.get("citations", []):
        listed |= C.keys(c["citation"])
    found, ay = set(), 0
    for d in b.get("documents", []):
        for kind, key, _ in C.find(d["text"]):
            if kind == "AUTHOR_YEAR":
                ay += 1
            else:
                found.add((kind, key))
    missing = sorted(v for _, v in found - listed)
    if missing:
        return result("G5", "HOLD", "DOIs or links in the documents with no check result: " + "; ".join(missing)
                      + ". Run sfi_citations.py check; for anything it could not check, ask the candidate to open it and record "
                      "the result (never another tool)")
    n = len(b.get("citations", []))
    extra = f"; {ay} author-year citation(s) found: review must match each to a checked source" if ay else ""
    return result("G5", "PASS", f"{n} citation(s) resolved; scan by {b['citation_scan']['by']} on {b['citation_scan']['checked_on']}"
                  f"{extra} (script part; review checks that each citation supports its claim)")


def _findings_gate(b, gate, sev):
    req = set(b.get("required_reviewers", []))
    done = {r["reviewer"] for r in b.get("review_reports", [])}
    if not req:
        return result(gate, "HOLD", "No required reviewers listed")
    # §2.4: CRITICAL and HIGH must be fixed. Anything but FIXED blocks.
    unresolved = [f["finding_id"] for f in b.get("findings", []) if f["severity"] == sev and f["status"] != "FIXED"]
    if unresolved:
        return result(gate, "FAIL", f"Unresolved {sev} findings: " + ", ".join(unresolved))
    reports = b.get("review_reports", [])
    rounds = {r.get("round", 1) for r in reports}
    last = max(rounds, default=1)
    latest = [r for r in reports if r.get("round", 1) == last]
    gaps = [str(n) for n in range(1, last) if n not in rounds]
    if gaps:
        return result(gate, "HOLD", f"No review reports for round(s) {', '.join(gaps)}. Keep every round's reports, "
                      "so earlier findings stay on the record")
    part = [f"round {n}: {', '.join(sorted(req - {r['reviewer'] for r in reports if r.get('round', 1) == n}))}"
            for n in range(1, last) if req - {r["reviewer"] for r in reports if r.get("round", 1) == n}]
    if part:  # RR-03: a dropped report could hold a CRITICAL finding
        return result(gate, "HOLD", "Earlier rounds lack reports from required reviewers (" + "; ".join(part)
                      + "). Keep every reviewer's report from every round")
    unchecked = [f["finding_id"] for f in b.get("findings", []) if f["severity"] == sev and f["status"] == "FIXED"
                 and f.get("rechecked_in_round") not in {n for n in rounds if n > f["round"]}]
    if unchecked:
        return result(gate, "HOLD", f"FIXED {sev} findings not re-checked by a later review round "
                      "(set rechecked_in_round and add that round's reports): " + ", ".join(unchecked))
    docs = [x["text"] for x in b.get("documents", [])]
    present = [f for f in b.get("findings", []) if f["severity"] == sev and f["status"] == "FIXED"
               and len(_quote_key(f.get("quote") or "")) >= 10 and any(_quote_in(_quote_key(f["quote"]), t) for t in docs)]
    # RR-01: a fix that added evidence or added text keeps the quote honestly; say so in fix_kind.
    still = [f["finding_id"] for f in present if f.get("fix_kind", "TEXT_CHANGED") == "TEXT_CHANGED"]
    if still:
        return result(gate, "HOLD", f"FIXED {sev} findings whose quoted text is still in a document: "
                      + ", ".join(still) + ". If the fix added evidence or added text, set fix_kind")
    unproven = [f"{f['finding_id']} ({why})" for f in present for why in [_fix_unproven(b, f, reports)] if why]
    if unproven:  # ADV-M05-02: fix_kind is a claim; the bundle must show it
        return result(gate, "HOLD", f"FIXED {sev} findings whose fix_kind the bundle does not show: "
                      + "; ".join(unproven))
    kept = [f"{f['finding_id']} ({f['fix_kind']})" for f in present]
    missing = sorted(req - {r["reviewer"] for r in latest})
    if missing:
        return result(gate, "HOLD", f"Reviews missing in round {last}: " + ", ".join(missing))
    current = doc_hashes(b)
    no_hash = sorted(r["reviewer"] for r in latest if "documents_sha256" not in r)
    if no_hash:
        return result(gate, "HOLD", f"Round {last} reports do not record which document versions were reviewed "
                      "(documents_sha256): " + ", ".join(no_hash))
    stale = sorted({doc for r in latest for doc in _hash_diff(r["documents_sha256"], current)})
    if stale:
        return result(gate, "HOLD", f"Documents changed after, or were not part of, the round {last} review: "
                      + ", ".join(stale) + ". Run a new review round")
    done = {r["reviewer"] for r in latest}
    loose = sorted(f"{r['reviewer']} (round {r.get('round', 1)})" for r in reports
                   if parse_report(r["report_text"]) is None)
    if loose:
        return result(gate, "HOLD", "Reports not in structured form (JSON findings), so dropped findings cannot "
                      "be checked: " + ", ".join(loose))
    iso = sorted({r["isolation"] for r in latest})
    # ADV-M06-15: the re-check round is not told about earlier findings, so the recorder re-reads these
    note = "" if not kept else ("; quoted text kept on purpose (fix_kind is the recorder's claim and the script checked "
                                "only its outline; the recorder must re-read these against the current text before "
                                "release, review-protocol §7.4): " + ", ".join(kept))
    return result(gate, "PASS", f"No unresolved {sev} findings; {len(done)} review(s) in round {last} saw the "
                  f"current documents; isolation: {', '.join(iso)}" + note)


def _fix_unproven(b, f, reports):
    """Why the bundle does not show the finding's fix_kind, or None (ADV-M05-02, RR6-01, RR6-02).
    Only the documents that still hold the quote count.
    EVIDENCE_ADDED: each part of the quote is covered whole by a claim in such a document that links to VERIFIED
    or CANDIDATE_CONFIRMED evidence.
    TEXT_ADDED: such a document, reviewed in the finding's round, differs from the version that round reviewed,
    and its text is not one of the versions that round reviewed under any name (ADV-M06-06, RR7-08)."""
    kind, key = f.get("fix_kind"), _quote_key(f["quote"])
    holders = {d["document_id"] for d in b.get("documents", []) if _quote_in(key, d["text"])}
    if kind == "EVIDENCE_ADDED":
        ledger = {e["evidence_id"]: e for e in b.get("evidence", [])}
        parts = [p for p in re.split(r"\s*\.{3,}\s*", key) if p]
        covers = [_flat(c["claim_text"]).strip(" .") for c in b.get("claims") or []
                  if c.get("document_id") in holders and ledger.get(c["evidence_id"], {}).get("state") in STRONG]
        bare = [p for p in parts if not any(p.strip(" .") in ct for ct in covers)]
        if parts and not bare:
            return None
        return ("EVIDENCE_ADDED, but no claim in " + ", ".join(sorted(holders)) + " covers the whole quoted text "
                "and links to VERIFIED or CANDIDATE_CONFIRMED evidence")
    if kind == "TEXT_ADDED":
        seen = [r["documents_sha256"] for r in reports if r.get("round", 1) == f["round"]
                and _is_hash_map(r.get("documents_sha256"))]
        if not seen:
            return f"TEXT_ADDED, but round {f['round']} reports record no document versions to compare"
        current = doc_hashes(b)
        # ADV-M06-06: a renamed copy of a reviewed document is not new text: a holder counts only if its
        # current text is not one of the versions the round reviewed
        old = {v for h in seen for v in h.values()}
        # RR7-08 (M07): only documents the round reviewed count. A new document that repeats the quote (a cover note,
        # a summary) does not show a change to the text the finding was about
        reviewed = {k for h in seen for k in h}
        kept = holders & reviewed
        if not any({k for k in _hash_diff(h, current) if current[k] not in old} & kept for h in seen):
            extra = sorted(holders - reviewed)
            return (f"TEXT_ADDED, but the reviewed document(s) holding the quote ({', '.join(sorted(kept)) or 'none'}) "
                    f"are unchanged since round {f['round']}"
                    + (f"; {', '.join(extra)} was not reviewed in that round and does not count" if extra else ""))
    return None


def count(text, unit):
    if unit == "words":
        return len(text.split())
    if unit == "characters":
        return len(text)
    return len(re.sub(r"\s", "", text))


def g11(b):
    checks = b.get("word_checks")
    if not checks:
        return result("G11", "HOLD", "No limits supplied")
    docs = {x["document_id"]: x["text"] for x in b.get("documents", [])}
    over, missing, ok = [], [], []
    for w in checks:
        if w["document_id"] not in docs:
            missing.append(w["document_id"])
            continue
        n = count(docs[w["document_id"]], w["unit"])
        if n > w["limit"]:
            over.append(f"{w['document_id']} {n}/{w['limit']} {w['unit']}")
        else:
            ok.append(f"{w['document_id']} {n}/{w['limit']} {w['unit']}")
    if over:
        return result("G11", "FAIL", "Over limit: " + "; ".join(over))
    if missing:
        return result("G11", "HOLD", "Documents not supplied: " + ", ".join(missing))
    how = {"words": "words split on whitespace", "characters": "all characters",
           "characters_no_spaces": "characters without whitespace"}
    units = sorted({how.get(w["unit"], w["unit"]) for w in checks})
    unchecked = sorted(set(docs) - {w["document_id"] for w in checks})
    tail = f"; no limit checked for: {', '.join(unchecked)}" if unchecked else ""
    return result("G11", "PASS", f"{len(checks)} limit(s) met: " + "; ".join(ok) +
                  f" (counted as {', '.join(units)}; the programme's own counting rule is not applied){tail}")


NO_TEXT = "NO_APPLICATION_TEXT"


def g13(b):
    pol = b.get("ai_use_policy")
    if not pol:
        return result("G13", "HOLD", "No AI-use policy record")
    log = b.get("assistance_log")
    if log is None:
        return result("G13", "HOLD", "No assistance log supplied")
    st = pol["state"]
    if st == "NOT_YET_CHECKED":
        return result("G13", "HOLD", "AI-use policy not yet checked (FR-D3)")
    if st == "CHECKED_BANNED" and log:
        return result("G13", "FAIL", f"Programme bans AI help; the log has {len(log)} assisted action(s)")
    if st == "CHECKED_RESTRICTED":
        allowed = {}
        for a in pol.get("actions", []):  # RV13-11 (M13): a repeated action name counts as its strictest entry
            old = allowed.get(a["action"])
            allowed[a["action"]] = a["permitted"] if old is None or ["YES", "UNCLEAR", "NO"].index(a["permitted"]) > ["YES", "UNCLEAR", "NO"].index(old) else old
        bad, unclear, no_text = [], [], []
        for e in log:
            # ADV-M07-10: help that writes no application text (questions, fact, deadline, word-count and citation
            # checks) is logged for a full disclosure with policy_action NO_APPLICATION_TEXT and mode MINIMUM.
            # It is the minimum-set floor, so RESTRICTED accepts it. BANNED does not (rules-ai-use §2)
            # RV8-05: not when the policy itself marks that name NO; each one is listed so review can check it
            if e.get("policy_action") == NO_TEXT and e.get("mode") == "MINIMUM" and allowed.get(NO_TEXT) not in ("NO", "UNCLEAR"):
                no_text.append(e["entry_id"])
                continue
            p = allowed.get(e.get("policy_action"))
            if p == "UNCLEAR":
                unclear.append(e["entry_id"])
            elif p != "YES":
                bad.append(f"{e['entry_id']} ({e['action'][:40]})")
        if bad:
            return result("G13", "FAIL", "Assisted actions not permitted by the policy: " + "; ".join(bad))
        if unclear:
            return result("G13", "HOLD", "Ask the programme; permission UNCLEAR for: " + ", ".join(unclear))
        if no_text:
            return result("G13", "PASS", f"{len(log)} logged action(s) fit the {st} policy (script part; logged mode is "
                          f"self-declared; review still needed). {len(no_text)} entry(ies) were accepted as writing no "
                          f"application text on the log's word: {', '.join(no_text)}. Review must check each against the text")
    return result("G13", "PASS", f"{len(log)} logged action(s) fit the {st} policy (script part; logged mode is self-declared; review still needed)")


def _norm(t, lower=True):
    t = INVISIBLE.sub("", unicodedata.normalize("NFKC", t))
    return t.lower() if lower else t


def _prep(t, keep_hyphen=False, lower=True):
    """Normalised and folded, line breaks kept; a hyphen at a line break joins the two parts (RR-08),
    with or without the hyphen (ADV-M05-17)."""
    t = re.sub(r"(\w)-[ \t]*\n\s*(\w)", r"\1-\2" if keep_hyphen else r"\1\2", _norm(t, lower).translate(FOLD))
    return re.sub(r"\s*-{2,}\s*", " - ", t)  # RR6-24: "--" and "---" typed for a dash


def _flat(t, keep_hyphen=False):
    """Normalised text for quote matching: white space made single, curly quotes and dashes folded."""
    return " ".join(_prep(t, keep_hyphen).split())


def _forms(t):
    """Both readings of a hyphen at a line break: a split word, or a real hyphenated word."""
    return [_flat(t), _flat(t, True)]


def _has(text, q):
    """q (already flat) is in text in either reading."""
    return any(q in f for f in _forms(text))


def _quote_key(q):
    """A reviewer's quote ready for matching: folded, with a leading or trailing ellipsis removed (RR-07)."""
    return _flat(q).strip(" .\u2026")


def _quote_in(key, text):
    """The quote is in the text; an ellipsis inside the quote stands for left-out words (ADV-M05-18)."""
    parts = [x for x in re.split(r"\s*\.{3,}\s*", key) if x]
    for form in _forms(text):
        pos, ok = 0, bool(parts)
        for part in parts:
            i = form.find(part, pos)
            if i < 0:
                ok = False
                break
            pos = i + len(part)
        if ok:
            return True
    return False


ABBREV = {"approx", "appx", "e.g", "i.e", "etc", "vs", "no", "nos", "dr", "mr", "mrs", "ms", "prof", "st", "ca",
          "fig", "vol", "est", "incl", "ref", "inc", "ltd", "co", "jan", "feb", "mar", "apr", "jun", "jul", "aug",
          "sep", "sept", "oct", "nov", "dec", "approximately"}


def _pieces(text, keep_hyphen=False):
    """Sentences and lines of a document (ADV-M05-15, -16): cut at line breaks and at . ! ? followed by a
    space, but not after a common abbreviation or a single letter; never at ; or :."""
    out = []
    for line in _logical_lines(_prep(text, keep_hyphen, lower=False)):  # case is needed to find sentence starts
        start = 0
        for m in re.finditer(r"[.!?]+\s+", line):
            nxt = line[m.end():m.end() + 1]
            if nxt and (nxt.islower() or nxt.isdigit()):  # RR6-04: "Ph.D. with", "9 a.m. we": no new sentence
                continue
            if m.group(0)[0] == ".":
                # RR6-19: look only at the word before the full stop, not back to the start of the sentence
                w = re.search(r"([\w.]+)$", line[max(start, m.start() - 40):m.start()])
                w = w.group(1).lower() if w else ""
                if w in ABBREV or (len(w) == 1 and w.isalpha()) or "." in w:  # "U.S.", "e.g."
                    continue
            out.append(line[start:m.end()])
            start = m.end()
        out.append(line[start:])
    return [" ".join(x.split()).lower() for x in out if x.strip()]


def _logical_lines(text):
    """Join hard-wrapped prose back into lines (RR6-03): a line that does not end a sentence joins the next
    when the next starts in lower case or the line ends with a comma. List items and CV lines stay apart."""
    lines, out = text.split("\n"), []
    for line in lines:
        if out and out[-1].strip() and line.strip() and not re.search(r"[.!?:;]\s*$", out[-1]) \
                and (line.lstrip()[0].islower() or out[-1].rstrip().endswith(",")):
            out[-1] = out[-1].rstrip() + " " + line.strip()
        else:
            out.append(line)
    return out


def _span(text, q):
    """The shortest run of whole sentences or lines that holds the quote q."""
    best = None
    for keep in (False, True):
        ps = _pieces(text, keep)
        for i in range(len(ps)):
            acc = ""
            for j in range(i, len(ps)):
                acc = (acc + " " + ps[j]).strip()
                if q in acc:
                    if best is None or len(acc) < len(best):
                        best = acc
                    break
                if len(acc) > len(q) + len(ps[i]) + len(ps[j]) + 2:
                    break
    return best


def _unquoted(b):
    """Claims whose claim_text is not a quote from their own document (ADV-M04-05)."""
    raw = {x["document_id"]: x["text"] for x in b.get("documents", [])}
    return [f"{c['claim_text'][:50]!r} not found in {c['document_id']}" for c in b.get("claims") or []
            if c["document_id"] not in raw or not _has(raw[c["document_id"]], _flat(c["claim_text"]))]


def _quote_note(b):
    """The quote problem as an extra sentence, so a FAIL is not hidden behind a HOLD (RR-09)."""
    bad = _unquoted(b)
    return ". Also: each claim_text must quote its document word for word: " + "; ".join(bad) if bad else ""


def _quote_hold(b, gate):
    bad = _unquoted(b)
    if bad:
        return result(gate, "HOLD", "Each claim_text must quote its document word for word: " + "; ".join(bad))
    return None


NOTE_STOP = {"yes", "no", "mild", "confirmed", "n/a", "na", "ok", "okay", "true", "false", "none", "unknown", "private",
             "noted", "stated", "verified", "current", "past", "recent", "ongoing", "managed", "stable", "disclosed",
             # RV15-02 (M15): severity, status, frequency and negation words
             "moderate", "severe", "controlled", "resolved", "declined", "pending", "occasionally", "sometimes",
             "applicable", "sure", "issues", "very", "not", "well", "fully", "partly", "mostly", "minor", "major"}


def g14(b):
    prof = b.get("profile")
    docs = b.get("documents")
    if not prof:
        return result("G14", "HOLD", "No profile supplied")
    if not docs:
        return result("G14", "HOLD", "No documents supplied")
    allowed = set(b.get("release_consent", []))
    # RR-02: only the documents go to the programme. Finding records stay in the candidate's store and
    # must quote what they flag, so a value there is a warning, not a FAIL.
    texts = [(x["document_id"], _norm(x["text"])) for x in docs]
    notes = [(f"finding {f['finding_id']}", _norm(" ".join(str(f.get(k) or "") for k in
              ("quote", "issue", "fix", "resolution", "recorder_note", "waiver_reason"))))
             for f in b.get("findings", [])]
    leaks, held = [], []
    for name, f in prof["fields"].items():
        if f["sensitivity"] != "SPECIAL_CATEGORY" or name in allowed:
            continue
        # RV11-02 (M11): the field's note is free text with the same sensitivity, so it is matched too.
        # RV12-01, RV12-02 (M12): a note is matched sentence by sentence, with white space made single and the
        # closing full stop dropped; a piece shorter than 3 words and 15 characters is not matched (a note such as
        # "yes" or "since 2019" would block every document that uses the word)
        pieces = []
        if isinstance(f["value"], str):
            pieces.append(_norm(f["value"].strip()))
        if isinstance(f.get("note"), str):
            # RV14-01 to RV14-05 (M14): the whole note is matched (3 words or 15 characters; a 1 to 2 word note too
            # unless it is a stop word or holds a digit). Each sentence is matched if it has 6 or more words, or 2 or
            # more words and a special word (M12's prefix test). A comma piece is matched only with 3 or more words
            # and a special word. No phrase lists here: they hid real leaks
            whole = " ".join(_norm(f["note"]).split()).strip(" ,:-.;")
            nw = len(whole.split())
            if nw >= 3 or len(whole) >= 15 or (1 <= nw <= 2 and whole not in NOTE_STOP and not re.search(r"\d", whole)
                                                  and not all(w in NOTE_STOP for w in whole.split())):
                pieces.append(whole)
            for s in re.split(r"[.;!?\n]+", f["note"]):
                s = " ".join(_norm(s).split()).strip(" ,:-")
                # RV15-01 (M15): a 1 or 2 word piece is kept when it holds a firm special word ("Epilepsy", "HIV positive")
                if len(s.split()) >= 6 or (len(s.split()) >= 2 and PR.note_has_special_word(s, strict=True)) or PR.note_has_firm_word(s):
                    pieces.append(s)
                if "," in s:
                    for c in s.split(","):
                        c = " ".join(c.split()).strip(" :-")
                        if (len(c.split()) >= 3 and PR.note_has_special_word(c, strict=True)) or PR.note_has_firm_word(c):
                            pieces.append(c)
        for val in pieces:
            if len(val) < 2:
                continue
            pat = re.compile(r"(?<!\w)" + re.escape(val).replace(r"\ ", r"\s+") + r"(?!\w)")
            leaks += [f"{name} in {where}" for where, t in texts if pat.search(t)]
            held += [f"{name} in {where}" for where, t in notes if pat.search(t)]
    if leaks:
        return result("G14", "FAIL", "Special category data without release consent: " + ", ".join(leaks))
    warn = ("" if not held else ". WARNING: finding records hold special category values; keep them in the "
            "candidate's store and never send them: " + ", ".join(held))
    return result("G14", "PASS", "No special category value found in the documents (exact-match only; paraphrases "
                  "and third parties need review)" + warn)


def g16(b):
    docs = b.get("documents")
    if not docs:
        return result("G16", "HOLD", "No documents supplied")
    hits = [f"{x['document_id']}: {m}" for x in docs for m in placeholders(x["text"])]
    if hits:
        return result("G16", "FAIL", "Placeholders remain: " + "; ".join(hits))
    held = [f"{x['document_id']}: {m}" for x in docs for m in quoted_notes(x["text"])]
    if held:  # RV9-01: a note inside quotation marks may be a real quotation or an unfinished note: review decides
        return result("G16", "HOLD", "Review: a bracketed note sits inside quotation marks. Confirm each is an editorial "
                      "insertion in a real quotation and not an unfinished note: " + "; ".join(held))
    return result("G16", "PASS", "No placeholders ([EVIDENCE NEEDED], [TODO], [TBC], [INSERT ...], XX)")


def g6(b):
    claims = b.get("claims")
    if not claims:
        return result("G6", "HOLD", "No claim list")
    unmarked = [c["claim_text"][:50] for c in claims if "central" not in c]
    if unmarked:
        return result("G6", "HOLD", "Mark every claim central (true) or not central (false). Not marked: "
                      + "; ".join(repr(x) for x in unmarked))
    if not any(c["central"] for c in claims):
        return result("G6", "HOLD", "No claim is marked central. Mark the claims the case rests on; review "
                      "confirms the central set")
    ledger = {e["evidence_id"]: e for e in b.get("evidence", [])}
    weak = [f"{c['claim_text'][:60]!r} is {ledger[c['evidence_id']]['state'] if c['evidence_id'] in ledger else 'unlinked'}"
            for c in claims if c.get("central") and (c["evidence_id"] not in ledger
                                                     or ledger[c["evidence_id"]]["state"] not in STRONG)]
    if weak:
        return result("G6", "FAIL", "Central claims need VERIFIED or CANDIDATE_CONFIRMED evidence: "
                      + "; ".join(weak) + _quote_note(b))
    held = _quote_hold(b, "G6")
    if held:
        return held
    n = sum(1 for c in claims if c.get("central"))
    return result("G6", "PASS", f"{n} central claim(s) rest on VERIFIED or CANDIDATE_CONFIRMED evidence "
                  "(script part; review checks that the central claims are marked and supported)")


def _numbers(text):
    return {n.replace(",", "") for n in NUMBER.findall(INVISIBLE.sub("", unicodedata.normalize("NFKC", text)))}


def g9(b):
    claims = b.get("claims")
    if not claims:
        return result("G9", "HOLD", "No claim list")
    held = _quote_hold(b, "G9")
    if held:
        return held
    ledger = {e["evidence_id"]: e for e in b.get("evidence", [])}
    off, clash = [], []
    by_ev = {}
    for c in claims:
        nums = _numbers(c["claim_text"])
        ev = ledger.get(c["evidence_id"])
        if ev is not None and nums - _numbers(ev["claim"]):
            off.append(f"{c['document_id']}: {sorted(nums - _numbers(ev['claim']))} in {c['claim_text'][:50]!r} "
                       f"not in ledger {c['evidence_id']}")
        if nums:
            by_ev.setdefault(c["evidence_id"], []).append((c["document_id"], nums))
    for ev, uses in by_ev.items():
        # A clash is one document agreeing with the ledger while another gives numbers the ledger lacks.
        # Documents that cite fewer of the ledger's numbers (a short citation) do not clash (M04 slice P2).
        if ev not in ledger:
            continue
        known = _numbers(ledger[ev]["claim"])
        docs = {}
        for doc, nums in uses:
            docs.setdefault(doc, set()).update(nums)
        agree = sorted(d for d, v in docs.items() if v <= known)
        differ = sorted(d for d, v in docs.items() if not v <= known)
        if agree and differ:
            clash.append(f"{ev}: " + "; ".join(f"{d} says {sorted(docs[d] - known)} (not in ledger)" for d in differ)
                         + f"; {', '.join(agree)} match the ledger")
    raw = {x["document_id"]: x["text"] for x in b.get("documents", [])}
    spans = {}
    for c in claims:
        # RR-05: a claim that quotes a sentence but leaves out its number hides that number from the check.
        # ADV-M05-14: the numbers of all claims on the same sentence, together, must cover it.
        q = _flat(c["claim_text"])
        span = _span(raw.get(c["document_id"], ""), q) if q else None
        if span:
            spans.setdefault((c["document_id"], span), []).append(c)
    for (doc, span), cs in spans.items():
        left = _numbers(span) - set().union(*(_numbers(c["claim_text"]) for c in cs))
        if left:
            off.append(f"{doc}: the sentence quoted by {cs[0]['claim_text'][:50]!r} also has "
                       f"{sorted(left)}; quote the number in a claim_text")
    if clash:
        return result("G9", "FAIL", "Documents give different numbers for the same evidence: " + " | ".join(clash))
    if off:
        return result("G9", "HOLD", "Numbers that do not match the ledger; check them by hand: " + "; ".join(off))
    return result("G9", "PASS", f"Numbers in {len(claims)} claim(s) match the ledger and each other (script part: "
                  "digits only; words, dates in prose and meaning need review)")


def g10(b):
    items = b.get("mandatory_items")
    if items is None:
        return result("G10", "HOLD", "No list of the programme's mandatory questions and items")
    if not items:
        return result("G10", "HOLD", "The mandatory item list is empty. Record the programme's questions, or "
                      "confirm from the official page that there are none")
    have = {x["document_id"] for x in b.get("documents", [])}
    missing = [f"{i['item_id']} ({i['text'][:40]})" for i in items if i["document_id"] not in have]
    if missing:
        return result("G10", "FAIL", "Mandatory items with no document: " + "; ".join(missing))
    return result("G10", "PASS", f"{len(items)} mandatory item(s) each have a document (script part: presence only; "
                  "review checks that each answer answers the question)")


def g12(b):
    rules = b.get("format_rules")
    if rules is None:
        return result("G12", "HOLD", "No format rules recorded from the programme's instructions")
    docs = {x["document_id"]: x["text"] for x in b.get("documents", [])}
    bad, missing, maybe = [], [], []
    for r in rules:
        t = docs.get(r["document_id"])
        if t is None:
            missing.append(r["document_id"])
            continue
        v, rule = r.get("value"), r["rule"]
        if rule == "no_links" and _link_sure(t):
            bad.append(f"{r['document_id']}: has a link ({_link_sure(t)!r})")
        elif rule == "no_links" and _link_maybe(t):
            maybe.append(f"{r['document_id']}: {_link_maybe(t)!r} may be a link")
        elif rule == "no_markdown" and MARKDOWN.search(t):
            bad.append(f"{r['document_id']}: has markdown formatting ({MARKDOWN.search(t).group(0).strip()!r})")
        elif rule == "no_markdown" and MARKDOWN_MAYBE.search(t):
            maybe.append(f"{r['document_id']}: {MARKDOWN_MAYBE.search(t).group(0).strip()!r} may be markdown")
        elif rule == "must_contain" and _flat(v) not in _flat(t):
            bad.append(f"{r['document_id']}: missing {v!r}")
        elif rule == "must_not_contain" and _flat(v) in _flat(t):
            bad.append(f"{r['document_id']}: contains {v!r}")
        elif rule == "max_lines" and len([ln for ln in t.splitlines() if ln.strip()]) > v:
            bad.append(f"{r['document_id']}: more than {v} non-empty lines")
    if bad:
        return result("G12", "FAIL", "Format rules broken: " + "; ".join(bad))
    if missing:
        return result("G12", "HOLD", "Documents not supplied: " + ", ".join(sorted(set(missing))))
    if maybe:
        return result("G12", "HOLD", "Check by hand; these may break a format rule: " + "; ".join(maybe))
    what = f"{len(rules)} recorded rule(s) met" if rules else "No script-checkable rules recorded"
    return result("G12", "PASS", what + " (script part; review checks the other instructions: file type, "
                  "fonts, naming, upload order)")


def g15(b):
    ap = b.get("candidate_approval")
    if ap is None:
        return result("G15", "PASS", "No approval recorded yet. This label is for the candidate's review; the "
                      "candidate approves before submitting, and SFI never submits")
    current = doc_hashes(b)
    changed = _hash_diff(ap["documents_sha256"], current)
    if changed:
        return result("G15", "FAIL", "The candidate's approval does not cover the current text of: "
                      + ", ".join(changed) + ". Ask the candidate to approve again")
    return result("G15", "PASS", f"Candidate approved the current text of {len(current)} document(s) on "
                  f"{ap['approved_on']}")


def g17(b):
    pol = b.get("ai_use_policy")
    if not pol:
        return result("G17", "HOLD", "No AI-use policy record")
    if pol["state"] == "NOT_YET_CHECKED":
        return result("G17", "HOLD", "AI-use policy not yet checked, so the disclosure rule is unknown")
    if "disclosure_required" not in pol:
        return result("G17", "HOLD", "The policy record does not say whether the programme asks for disclosure")
    if not pol["disclosure_required"]:
        return result("G17", "PASS", "The programme does not ask for an AI-use disclosure")
    dis = b.get("disclosure")
    if dis is None:
        return result("G17", "HOLD", "Disclosure required: prepare a statement from the assistance log and add "
                      "it as bundle.disclosure")
    text = next((x["text"] for x in b.get("documents", []) if x["document_id"] == dis["document_id"]), None)
    if text is None:
        return result("G17", "HOLD", f"Disclosure document {dis['document_id']} not supplied")
    text = _flat(text)
    tools = sorted({e["tool"] for e in b.get("assistance_log", [])
                    if not re.search(r"(?<!\w)" + re.escape(_flat(e["tool"])) + r"(?!\w)", text)})
    if tools:
        return result("G17", "FAIL", "The disclosure does not name tools in the assistance log: " + ", ".join(tools))
    return result("G17", "PASS", f"Disclosure statement in {dis['document_id']} names every logged tool "
                  "(script part; the candidate decides the final wording)")


def run(b):
    gates = [g1(b), g2(b), g3(b), g4(b), g5(b), g6(b), _findings_gate(b, "G7", "CRITICAL"),
             _findings_gate(b, "G8", "HIGH"), g9(b), g10(b), g11(b), g12(b), g13(b), g14(b), g15(b),
             g16(b), g17(b)]
    gates.sort(key=lambda g: int(g["gate"][1:]))
    label = sorted(V.expected_labels(gates) - {"DRAFT"})[0]
    rep = {
        "schema_version": "1.0",
        "artifact_id": b["artifact_id"],
        "generated_at": b["today"] + "T00:00:00Z",
        "offline": b["offline"],
        "gates": gates,
        "release_label": label,
        "engine_version": ENGINE_VERSION,
        "input_sha256": bundle_hash(b),
    }
    if b.get("review_reports"):
        rep["review_reports"] = [{"reviewer": r["reviewer"], "round": r.get("round", 1),
                                  "report_sha256": hashlib.sha256(r["report_text"].encode("utf-8")).hexdigest()}
                                 for r in sorted(b["review_reports"], key=lambda r: (r.get("round", 1), r["reviewer"]))]
    return rep


def bundle_hash(b):
    canon = json.dumps(b, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle")
    ap.add_argument("--hash-documents", metavar="BUNDLE")
    ap.add_argument("--out")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--verify", metavar="REPORT")
    a = ap.parse_args(argv)
    if a.hash_documents:
        try:
            with open(a.hash_documents, encoding="utf-8") as f:
                hb = V.load_json(f)
        except (OSError, ValueError) as exc:
            print(f"error: cannot read bundle: {exc}", file=sys.stderr)
            return 2
        errs = []
        _items(hb if isinstance(hb, dict) else {}, "documents", {"document_id": _is_str, "text": _is_str}, errs)
        if errs or not isinstance(hb, dict) or not hb.get("documents"):
            print("error: bundle needs a documents list of {document_id, text}", file=sys.stderr)
            return 2
        print(json.dumps(doc_hashes(hb), indent=1, sort_keys=True))
        return 0
    if not a.bundle:
        ap.error("--bundle is required")
    try:
        with open(a.bundle, encoding="utf-8") as f:
            b = V.load_json(f)
    except (OSError, ValueError) as exc:
        print(f"error: cannot read bundle: {exc}", file=sys.stderr)
        return 2
    try:
        errs = validate_bundle(b)
    except Exception as exc:  # malformed input must never crash past this point
        errs = [f"bundle could not be checked: {type(exc).__name__}: {exc}"]
    if errs:
        print("INVALID BUNDLE. No gates run.", file=sys.stderr)
        for e in errs:
            print("  - " + e, file=sys.stderr)
        return 2
    rep = run(b)
    if a.verify:
        try:
            with open(a.verify, encoding="utf-8") as f:
                stored = V.load_json(f)
        except (OSError, ValueError) as exc:
            print(f"error: cannot read report: {exc}", file=sys.stderr)
            return 2
        if not isinstance(stored, dict):
            print("error: the stored report is not a JSON object", file=sys.stderr)
            return 2
        # Compare canonical JSON, not Python values: 0 == False in Python, but not in the contract.
        if json.dumps(stored, sort_keys=True) == json.dumps(rep, sort_keys=True):
            print(f"VERIFIED: report matches a fresh run of {ENGINE_VERSION} on this bundle")
            return 0
        diff = sorted(k for k in set(stored) | set(rep) if k not in stored or k not in rep
                      or json.dumps(stored[k], sort_keys=True) != json.dumps(rep[k], sort_keys=True))
        if stored.get("engine_version") != rep["engine_version"]:
            print(f"OLDER ENGINE: the report was made by {stored.get('engine_version')!r}, not {ENGINE_VERSION}. "
                  "Re-run the gates on the bundle and use the new report")
            return 4
        print("NOT VERIFIED: report differs from a fresh run in: " + ", ".join(diff))
        return 1
    rep_errs = V.validate(rep, "gate-report")
    if rep_errs:
        print("internal error: gate report failed its own contract: " + "; ".join(rep_errs), file=sys.stderr)
        return 2
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
    if a.format == "json":
        print(json.dumps(rep, indent=1))
    else:
        for g in rep["gates"]:
            print(f"{g['gate']:<4} {g['status']:<8} {g['detail']}")
        print(f"Release label: {rep['release_label']}")
    sts = {g["status"] for g in rep["gates"]}
    return 1 if "FAIL" in sts else (0 if sts == {"PASS"} else 3)


if __name__ == "__main__":
    sys.exit(main())
