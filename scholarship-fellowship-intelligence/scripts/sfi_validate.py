#!/usr/bin/env python3
"""Validate an SFI record against its contract.

Usage:
  python3 -I sfi_validate.py --contract eligibility --file record.json [--format text|json]
  python3 -I sfi_validate.py --list

Checks a strict subset of JSON Schema (type, enum, const, required, properties,
additionalProperties, items, minItems, minimum, maximum, minLength, maxLength, pattern,
format date and date-time, $ref) and then the contract's own rules.

Exit codes: 0 valid, 1 invalid, 2 usage or file error.
Bad input is never repaired: it fails. Standard library only. No network.
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_DIR = os.path.join(os.path.dirname(HERE), "schemas")

CONTRACTS = [
    "candidate-profile", "evidence-entry", "opportunity", "eligibility",
    "ai-use-policy", "assistance-log-entry", "rubric", "fit-result",
    "review-finding", "gate-report", "tracker-entry", "source-entry",
]

# Directive bands (FR-C10): 85 high priority, 70 strong, 55 conditional, below 55 low.
BANDS = [(85, "HIGH_PRIORITY"), (70, "STRONG"), (55, "CONDITIONAL_FIT"), (0, "LOW")]

# FR-C9: wording that presents a fit score as a probability.
PROBABILITY_WORDS = re.compile(
    r"\b(chance|chances|likelihood|likely|unlikely|probable|probably|probability|odds|"
    r"guarantee[sd]?|will be (?:accepted|selected|admitted))\b", re.I)
# FR-C9 also lists "%" next to a fit score. Any percent sign in fit wording is flagged.
PERCENT = re.compile(r"\d\s*%|\bper ?cent\b", re.I)


# Method confidence ceilings, from M01 source ledger v1.1. CANDIDATE-PASTED is a new
# method proposed in M02 (page text pasted by the candidate); its ceiling is a design value.
CONF_ORDER = {"LOW": 0, "MEDIUM": 1, "MEDIUM_HIGH": 2, "HIGH": 3}
METHOD_CEILING = {"OPENED-FULL": "HIGH", "OPENED-PARTIAL": "MEDIUM_HIGH",
                  "OPENED-EXCERPT": "HIGH", "SEARCH-SNIPPET": "MEDIUM",
                  "LOCAL-INSPECTION": "HIGH", "CANDIDATE-PASTED": "MEDIUM"}

_cache = {}


def load_schema(name):
    if name not in _cache:
        with open(os.path.join(SCHEMA_DIR, name), encoding="utf-8") as f:
            _cache[name] = json.load(f)
    return _cache[name]


def resolve(ref, current):
    file_part, _, frag = ref.partition("#")
    doc = load_schema(file_part) if file_part else current
    node = doc
    for part in [p for p in frag.split("/") if p]:
        node = node[part]
    return node, doc


TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def _valid_date(v):
    try:
        dt.date.fromisoformat(v)
        return re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) is not None
    except ValueError:
        return False


def _valid_datetime(v):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:\d{2})", v):
        return False
    # Python 3.9 and 3.10 accept only 3 or 6 fraction digits; 3.11+ accept any number. Use 6 on every version (CC-246).
    v = re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), v, count=1)
    try:
        dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def check(value, schema, doc, path, errors):
    if "$ref" in schema:
        target, tdoc = resolve(schema["$ref"], doc)
        check(value, target, tdoc, path, errors)
        return
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must be {schema['const']!r}")
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
        return
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(TYPES[x](value) for x in types):
            errors.append(f"{path}: expected {'/'.join(types)}, got {type(value).__name__}")
            return
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: empty or too short")
        if len(value) > schema.get("maxLength", len(value)):  # M10: the schemas use maxLength; it was ignored before
            errors.append(f"{path}: too long (at most {schema['maxLength']} characters)")
        if "pattern" in schema and not re.fullmatch(schema["pattern"].removeprefix("^").removesuffix("$"), value):
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
        fmt = schema.get("format")
        if fmt == "date" and not _valid_date(value):
            errors.append(f"{path}: {value!r} is not a valid YYYY-MM-DD date")
        if fmt == "date-time" and not _valid_datetime(value):
            errors.append(f"{path}: {value!r} is not a valid date-time with timezone")
    if TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value} above maximum {schema['maximum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: needs at least {schema['minItems']} item(s)")
        if "items" in schema:
            for i, item in enumerate(value):
                check(item, schema["items"], doc, f"{path}[{i}]", errors)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: required field missing")
        extra = schema.get("additionalProperties", True)
        for key, v in value.items():
            if key in props:
                check(v, props[key], doc, f"{path}.{key}", errors)
            elif extra is False:
                errors.append(f"{path}.{key}: unknown field")
            elif isinstance(extra, dict):
                check(v, extra, doc, f"{path}.{key}", errors)


# ---- contract rules (beyond JSON Schema) ----

def rules_eligibility(r, e):
    for i, c in enumerate(r.get("criteria", [])):
        p = f"$.criteria[{i}]"
        if c.get("state") == "CONDITIONAL":
            for k in ("condition", "condition_due", "condition_source_id"):
                if k not in c:
                    e.append(f"{p}: CONDITIONAL needs {k} (M01/07 §2.2)")
        if c.get("state") == "UNKNOWN" and "question" not in c:
            e.append(f"{p}: UNKNOWN needs a question or research task (FR-C4)")


def rules_rubric(r, e):
    ws = [c.get("weight", 0) for c in r.get("criteria", []) if isinstance(c.get("weight"), (int, float))]
    if ws and abs(sum(ws) - 1.0) > 0.001:
        e.append(f"$.criteria: weights sum to {sum(ws):.3f}, must sum to 1")
    ids = [c.get("criterion_id") for c in r.get("criteria", [])]
    if len(ids) != len(set(ids)):
        e.append("$.criteria: criterion_id values must be unique")
    if r.get("basis") == "PROGRAMME_PUBLISHED":
        for k in ("source_id", "checked_on", "opportunity_id", "cycle"):
            if k not in r:
                e.append(f"$.{k}: required when basis is PROGRAMME_PUBLISHED (FR-C6)")
        for i, c in enumerate(r.get("criteria", [])):
            if "verbatim" not in c:
                e.append(f"$.criteria[{i}].verbatim: published criteria are captured verbatim (FR-D1)")


def band_for(total):
    for floor, name in BANDS:
        if total >= floor:
            return name
    return "LOW"


def rules_fit(r, e):
    t = r.get("total")
    if isinstance(t, (int, float)) and r.get("band") and r["band"] != band_for(t):
        e.append(f"$.band: {r['band']} does not match total {t} (expected {band_for(t)})")
    texts = [("$.summary", r.get("summary", ""))]
    texts += [(f"$.scores[{i}].judgment", s.get("judgment", "")) for i, s in enumerate(r.get("scores", []))]
    for p, txt in texts:
        txt = unicodedata.normalize("NFKC", txt or "")
        m = PROBABILITY_WORDS.search(txt) or PERCENT.search(txt)
        if m:
            e.append(f"{p}: probability wording {m.group(0)!r} is not allowed (FR-C9)")
    ids = [x.get("criterion_id") for x in r.get("scores", [])]
    if len(ids) != len(set(ids)):
        e.append("$.scores: criterion_id values must be unique")
    vals = [x["score"] for x in r.get("scores", [])]
    if vals and isinstance(t, (int, float)) and not (min(vals) - 0.01 <= t <= max(vals) + 0.01):
        e.append(f"$.total: {t} lies outside the criterion scores ({min(vals)}-{max(vals)}); a weighted total cannot")


def rules_policy(r, e):
    st = r.get("state")
    if st and st != "NOT_YET_CHECKED":
        for k in ("checked_on", "source_id"):
            if k not in r:
                e.append(f"$.{k}: required once the policy is checked")
    if st == "CHECKED_RESTRICTED" and not r.get("actions"):
        e.append("$.actions: CHECKED_RESTRICTED needs a permitted-actions list (FR-D2)")
    if st in ("CHECKED_RESTRICTED", "CHECKED_BANNED") and "policy_quote" not in r:
        e.append("$.policy_quote: quote the policy text that restricts AI use")


def rules_assist(r, e):
    st, mode = r.get("policy_state_at_time"), r.get("mode")
    if st == "NOT_YET_CHECKED" and mode != "MINIMUM":
        e.append("$.mode: only MINIMUM actions are allowed while the policy is NOT_YET_CHECKED (FR-D3)")
    if st == "CHECKED_BANNED":
        e.append("$.policy_state_at_time: the programme bans AI help; no assisted action can be recorded as allowed")
    if st == "CHECKED_RESTRICTED" and "policy_action" not in r:
        e.append("$.policy_action: under a RESTRICTED policy, name the permitted action this help falls under (FR-D3)")
    if mode == "DRAFT":
        # FR-G2: draft needs policy permission. Under RESTRICTED, gate G13 checks policy_action
        # against the policy's actions list. D-02: the candidate must opt in and acknowledge the risk.
        if st not in ("CHECKED_SILENT", "CHECKED_RESTRICTED"):
            e.append("$.mode: DRAFT needs a checked policy that does not ban it")
        if r.get("risk_acknowledged") is not True:
            e.append("$.risk_acknowledged: DRAFT mode needs the candidate's recorded acknowledgement (D-02)")


def rules_finding(r, e):
    sev, st = r.get("severity"), r.get("status")
    if sev in ("CRITICAL", "HIGH") and st in ("WAIVED", "WONT_FIX"):
        e.append(f"$.status: {sev} findings must be fixed; {st} is not allowed (M01/07 §2.4)")
    if st == "WAIVED" and ("waiver_reason" not in r or r.get("waived_by") != "CANDIDATE"):
        e.append("$.status: a waiver needs waiver_reason and waived_by CANDIDATE")
    if st == "FIXED" and "resolution" not in r:
        e.append("$.resolution: a FIXED finding must say what fixed it and which round re-checked it")
    rc = r.get("rechecked_in_round")
    if isinstance(rc, int) and isinstance(r.get("round"), int) and rc <= r["round"]:
        e.append("$.rechecked_in_round: must be a later round than the finding's round")
    if rc is not None and st != "FIXED":
        e.append("$.rechecked_in_round: only a FIXED finding is re-checked")


def rules_evidence(r, e):
    st = r.get("state")
    if st == "CONTRADICTED" and not r.get("contradicts"):
        e.append("$.contradicts: CONTRADICTED needs the id of the conflicting entry")
    if st == "CANDIDATE_CONFIRMED":
        if r.get("set_by") != "CANDIDATE":
            e.append("$.set_by: only the candidate can set CANDIDATE_CONFIRMED")
        if "expires_on" not in r:
            e.append("$.expires_on: CANDIDATE_CONFIRMED expires after 12 months (M01/07 §2.1)")
        else:
            rec, exp = dt.date.fromisoformat(r["recorded_on"]), dt.date.fromisoformat(r["expires_on"])
            if (exp - rec).days > 366 or exp < rec:
                e.append("$.expires_on: must be within 12 months of recorded_on (M01/07 §2.1)")
    if st == "VERIFIED":
        if r.get("set_by") != "SFI":
            e.append("$.set_by: VERIFIED is set by SFI from a supplied document (M01/07 §2.1)")
        if "support" not in r:
            e.append("$.support: VERIFIED needs the supporting document")


def _tz_ok(name):
    try:
        import zoneinfo
        if not zoneinfo.available_timezones():
            return re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)+|UTC", name) is not None
        zoneinfo.ZoneInfo(name)
        return True
    except Exception:
        return False


def rules_opportunity(r, e):
    d = r.get("deadline")
    if isinstance(d, dict):
        has_tz, amb = "timezone" in d, d.get("timezone_ambiguous") is True
        if not has_tz and not amb:
            e.append("$.deadline: give an IANA timezone or set timezone_ambiguous true (FR-B6)")
        if has_tz and amb:
            e.append("$.deadline: timezone and timezone_ambiguous cannot both be set")
        if has_tz and not _tz_ok(d["timezone"]):
            e.append(f"$.deadline.timezone: {d['timezone']!r} is not a known IANA timezone")
    if r.get("window_status") == "OPEN" and "deadline" not in r:
        e.append("$.deadline: OPEN needs a deadline")


# Engines that run all 17 gates. Earlier engines left gates NOT_RUN, so READY from them is not trusted.
READY_ENGINES = {"sfi_gates 1.14.0", "sfi_gates 1.13.0", "sfi_gates 1.12.0", "sfi_gates 1.11.0", "sfi_gates 1.10.0", "sfi_gates 1.9.0", "sfi_gates 1.8.0", "sfi_gates 1.7.0", "sfi_gates 1.6.0", "sfi_gates 1.5.0", "sfi_gates 1.3.0", "sfi_gates 1.3.1", "sfi_gates 1.3.2", "sfi_gates 1.4.0"}


def expected_labels(gates):
    """Allowed release labels for a list of gate results (M01/07 §2.5)."""
    sts = [g.get("status") for g in gates]
    if "FAIL" in sts:
        return {"BLOCKED"}
    if "HOLD" in sts or "NOT_RUN" in sts or len({g.get("gate") for g in gates}) < 17:
        return {"HOLD", "DRAFT"}
    return {"READY_FOR_CANDIDATE_REVIEW"}


def rules_gate_report(r, e):
    names = [g.get("gate") for g in r.get("gates", [])]
    if len(names) != len(set(names)):
        e.append("$.gates: each gate may appear once")
    if r.get("offline") is True:
        for g in r.get("gates", []):
            if g.get("gate") in ("G3", "G5") and g.get("status") == "PASS":
                e.append(f"$.gates: {g['gate']} cannot PASS offline (NFR-9)")
    if r.get("release_label") == "READY_FOR_CANDIDATE_REVIEW" and not (r.get("engine_version") and r.get("input_sha256")):
        e.append("$: READY_FOR_CANDIDATE_REVIEW needs engine_version and input_sha256 from a real engine run (M03)")
    elif r.get("release_label") == "READY_FOR_CANDIDATE_REVIEW" and r.get("engine_version") not in READY_ENGINES:
        e.append(f"$.engine_version: READY_FOR_CANDIDATE_REVIEW is accepted only from {sorted(READY_ENGINES)} "
                 "(earlier engines did not run all 17 gates) (M04)")
    allowed = expected_labels(r.get("gates", []))
    if r.get("release_label") not in allowed:
        e.append(f"$.release_label: {r.get('release_label')} inconsistent with gate results (allowed: {sorted(allowed)})")


# Proposed design value (M02): tier 4 sources (aggregators, unknown sites) cap at LOW.
TIER_CEILING = {4: "LOW"}


def rules_source(r, e):
    m, c = r.get("method"), r.get("confidence")
    tc = TIER_CEILING.get(r.get("tier"))
    if tc and c in CONF_ORDER and CONF_ORDER[c] > CONF_ORDER[tc]:
        e.append(f"$.confidence: {c} exceeds the tier {r.get('tier')} ceiling {tc}")
    if m in METHOD_CEILING and c in CONF_ORDER and CONF_ORDER[c] > CONF_ORDER[METHOD_CEILING[m]]:
        e.append(f"$.confidence: {c} exceeds the {m} ceiling {METHOD_CEILING[m]}")


def _partial(v):
    """(year, month, day) of a YYYY, YYYY-MM or YYYY-MM-DD date, with 0 for a part not given; None if it is not real."""
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", v):
        return None
    parts = v.split("-")
    if any(x == "00" for x in parts[1:]):  # RV9-07: a written month or day 00 is not a real date
        return None
    y, m, d = (int(x) for x in (parts + ["0", "0"])[:3])
    try:
        dt.date(y, m or 1, d or 1)  # year 0 raises ValueError: not a real year
    except ValueError:
        return None
    return (y, m, d)


def _later(a, b):
    """True if date a is after date b, comparing only the parts both dates give (RV9-08): "2020-05" to "2020" is fine."""
    k = 3 if a[2] and b[2] else 2 if a[1] and b[1] else 1
    return a[:k] > b[:k]


def rules_profile(r, e):
    if r.get("consent", {}).get("data_storage") is not True:
        e.append("$.consent.data_storage: a stored profile needs the candidate's consent")
    for name, f in (r.get("fields") or {}).items():  # SP-11 (M08): since and until
        if not isinstance(f, dict):
            continue
        a, b = (_partial(f.get(k)) if k in f else (0, 0, 0) for k in ("since", "until"))
        for k, v in (("since", a), ("until", b)):
            if v is None:
                e.append(f"$.fields.{name}.{k}: not a real date (use YYYY, YYYY-MM or YYYY-MM-DD)")
        if a and b and a[0] and b[0] and _later(a, b):
            e.append(f"$.fields.{name}: since ({f['since']}) is after until ({f['until']})")


def rules_tracker(r, e):
    if r.get("status") == "SUBMITTED_BY_CANDIDATE" and r.get("status_set_by") != "CANDIDATE":
        e.append("$.status_set_by: only the candidate can mark an application submitted (M01/07 §2.5)")
    if r.get("status") == "READY_FOR_CANDIDATE_REVIEW" and "gate_report_ref" not in r:
        e.append("$.gate_report_ref: READY needs the gate report that allowed it")


RULES = {
    "eligibility": rules_eligibility, "rubric": rules_rubric, "fit-result": rules_fit,
    "ai-use-policy": rules_policy, "assistance-log-entry": rules_assist,
    "review-finding": rules_finding, "evidence-entry": rules_evidence,
    "opportunity": rules_opportunity, "gate-report": rules_gate_report,
    "source-entry": rules_source, "candidate-profile": rules_profile,
    "tracker-entry": rules_tracker,
}


def _reject_constant(name):
    raise ValueError(f"{name} is not allowed in SFI records")


def load_json(f):
    """json.load that rejects NaN and Infinity."""
    return json.load(f, parse_constant=_reject_constant)


def validate(record, contract):
    if contract not in CONTRACTS:
        raise ValueError(f"unknown contract {contract!r}")
    schema = load_schema(f"{contract}.schema.json")
    errors = []
    check(record, schema, schema, "$", errors)
    # Contract rules assume a schema-valid record, so they run only when the schema passed.
    if not errors and contract in RULES:
        RULES[contract](record, errors)
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--contract")
    ap.add_argument("--file")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args(argv)
    if a.list:
        print("\n".join(CONTRACTS))
        return 0
    if not a.contract or not a.file:
        print("error: --contract and --file are required", file=sys.stderr)
        return 2
    if a.contract not in CONTRACTS:
        print(f"error: unknown contract {a.contract!r}. Use --list.", file=sys.stderr)
        return 2
    try:
        with open(a.file, encoding="utf-8") as f:
            record = load_json(f)
    except (OSError, ValueError) as exc:
        print(f"error: cannot read {a.file}: {exc}", file=sys.stderr)
        return 2
    try:
        errors = validate(record, a.contract)
    except Exception as exc:  # malformed input must give exit 2, never a crash
        print(f"error: record could not be checked: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if a.format == "json":
        print(json.dumps({"contract": a.contract, "valid": not errors, "errors": errors}, indent=1))
    else:
        print(f"{'VALID' if not errors else 'INVALID'}: {a.file} ({a.contract})")
        for err in errors:
            print("  - " + err)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
