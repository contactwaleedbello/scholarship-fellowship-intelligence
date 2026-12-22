#!/usr/bin/env python3
"""Candidate profile helper for onboarding (mode 6) and updates (mode 7). Standard library only. No network.
Reads files; never writes. Store a profile only with sfi_store.py put.

Usage:
  sfi_profile.py catalogue [--all] [--format text|json]
  sfi_profile.py check --file PROFILE.json --today YYYY-MM-DD [--format text|json]
  sfi_profile.py diff --old OLD.json --new NEW.json [--format text|json]
  sfi_profile.py readback --file PROFILE.json

catalogue  The questions to ask at onboarding, core fields first (templates/profile-fields.json). With --all,
           also the fields to ask only when a programme rule needs them.
check      Flags, each with the field:
             FORBIDDEN          an identity number, passport, bank or document field, or a value that looks like an
                                identity number (many, not all: 9 or more digits, letters with 6 to 9 digits, an ID word followed
                                by 6 or more digits; years, dates, links and DOIs do not count). Remove it first
             NOT_NEEDED         contact details: SFI never contacts anyone, so they are not needed
             NO_CONSENT         consent.data_storage is false: store nothing
             SENSITIVITY_LOW    stored with a lower sensitivity than the catalogue gives (blocks storing), or
                                than a special-category name suggests (a warning)
             SPECIAL_CATEGORY   a special-category field: keep it only if the candidate raised it and a rule needs it
             SFI_INFERRED       a profile fact SFI inferred: confirm it with the candidate or remove it
             STALE              a fact that changes over time, recorded more than 365 days ago: re-confirm it
             MINOR              age_18_or_over is false: involve a parent or guardian before storing, and collect
                                only what the task needs (RK-25)
             MISSING_CORE       a core field not yet recorded (information, not an error)
diff       Every field added, removed or changed between two versions. Checks that the new profile_version is the
           old one plus 1, that the candidate id is the same, and that each changed or removed field has a history
           entry with its old value and the new profile's updated_on. Lists the changes to confirm with the candidate.
readback   The profile in plain text, for the candidate to confirm before it is stored.

Exit codes: 0 ok (check: no FORBIDDEN, NO_CONSENT or catalogue SENSITIVITY_LOW; diff: consistent); 1 check found
one of those, or diff found an inconsistency or a level below the catalogue's; 2 bad input.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = os.path.join(HERE, "..", "templates", "profile-fields.json")
sys.path.insert(0, HERE)
import sfi_validate as V  # noqa: E402

RANK = {"NORMAL": 0, "SENSITIVE": 1, "SPECIAL_CATEGORY": 2}
ID_TOKENS = {"passport", "ssn", "nin", "nino", "brp", "cpf", "aadhaar", "iban", "password"}
# RR7-11 (M07): pin, sin and tin are also ordinary words (tin_mining_research). They count only as the whole name,
# or with an ID ending (tin_number)
ID_AMBIGUOUS = {"pin", "sin", "tin"}
ID_OWNERS = {"ni", "national", "student", "tax", "document", "identity", "insurance", "card", "social", "permit", "visa",
             "licence", "license", "passport", "residence", "voter", "health", "account"}
ID_ENDS = {"id", "no", "num", "number", "nr", "code"}
# ADV-M06-02: special-category fields are flagged by name too, not only when the catalogue lists them.
# RR7-05 (M07): immigration, asylum, genetic, biometric, caste and belief fields added
SPECIAL_STEMS = ("disab", "religio", "faith", "ethnic", "racial", "sexual", "sexuality", "political", "diagnos",
                 "pregnan", "criminal", "conviction", "mental", "illness", "immigra", "refugee", "asylum", "genetic",
                 "biometric", "dyslexi", "caste", "belief", "disorder", "impairment", "tribe", "tribal", "lgbt",
                 "medicat", "chronic", "therap")
# RV11-02: extra stems tried only on a note, where a health fact is written in plain words
NOTE_STEMS = ("depress", "anxiet", "diabet", "cancer", "epilep", "sick", "bipolar", "schizo", "psychiat", "chemo",
              "trauma", "addict", "wheelchair", "pregnan", "health", "medical", "prison", "imprison", "arrest", "union",
              "deaf", "blind", "gay", "lesbian", "bisexual", "queer", "transgender", "muslim", "christian", "jewish",
              "ptsd", "stroke", "hospitalis", "hospitaliz", "surgery", "hindu", "sikh", "buddhis", "church", "mosque", "synagogue", "temple", "sabbath", "prayer", "fasting")
# RV13-06 (M13): these short or common words are matched as whole words only, and not inside the study and
# organisation phrases below ("European Union", "Churchill Fellowship", "Temple University", "Global Health")
# RV14-02, RV14-03 (M14): only these words are matched whole (or as a plural), because they sit inside ordinary words
# ("Churchill", "Templeton", "healthy"). Every other note word is matched as a prefix, so "prisoner", "Christianity",
# "deafness" and "sickle" count. The skip lists are tested one sentence at a time and never skip across a full stop.
NOTE_EXACT = {"gay", "union", "church", "temple", "health", "medical", "christian", "hindu", "blind"}
_NOTE_SKIP_PREV = {"union": {"european", "african", "students", "student", "soviet", "caribbean", "arab"},
                   "blind": {"double", "single", "triple", "window", "roller", "venetian"}, "health": {"public", "global", "world"},
                   "medical": {"school"}}
_NOTE_SKIP_NEXT = {"temple": {"university", "college", "street", "road"}, "christian": {"aid"},
                   "blind": {"review", "reviewed", "reviewing", "trial", "study", "peer"},
                   "health": {"school", "policy", "research", "science", "sciences", "economics", "ministry",
                              "department", "sector"},
                   "medical": {"school", "degree", "research", "student", "students", "science", "sciences"},
                   "union": {"council"}}
_NOTE_PLUS = ("churchgo", "unionis", "unioniz", "christianit", "hinduism", "blindness")
_NOTE_ENDS = ("s", "es", "ed", "ing")  # RV15-04, 05: plurals and verb forms of a skip-listed word


def _is_exact(w):
    return w in NOTE_EXACT or any(w.endswith(e) and w[:-len(e)] in NOTE_EXACT for e in ("s", "es")) or w.startswith(_NOTE_PLUS)


def _skip_base(w):
    keys = _NOTE_SKIP_PREV.keys() | _NOTE_SKIP_NEXT.keys()
    for e in ("",) + _NOTE_ENDS:
        if w.endswith(e) and w[:len(w) - len(e)] in keys:
            return w[:len(w) - len(e)]
    return w


# RV15-01 (M15): words that sit in ordinary phrases are not "firm"; a 1 or 2 word note piece with a firm word is kept
_PRONE = {"union", "blind", "christian", "temple", "church", "health", "medical"}  # "gay" and "hindu" are firm


def note_has_firm_word(text):
    nt = re.findall(r"[a-z]+", unicodedata.normalize("NFKC", str(text)).lower())
    return any((w.startswith(SPECIAL_STEMS + NOTE_STEMS) or w in SPECIAL_TOKENS)
               and (w.startswith(_NOTE_PLUS) or not w.startswith(tuple(_PRONE))) for w in nt)


def note_has_special_word(text, strict=False):
    """True if a note holds a health, belief or similar word (RV11-02). `check` uses the default test (whole-word
    words and skip phrases, RV13-06). Gate G14 uses strict=True: the plain prefix test of M12, no skip phrases, so a
    leak is never hidden by a phrase list (RV14-02, 03, 05)."""
    if strict:
        nt = re.findall(r"[a-z]+", unicodedata.normalize("NFKC", str(text)).lower())
        return any(w.startswith(SPECIAL_STEMS + NOTE_STEMS) or w in SPECIAL_TOKENS for w in nt)
    stems = SPECIAL_STEMS + tuple(x for x in NOTE_STEMS if x not in NOTE_EXACT)
    for frag in re.split(r"[.;!?\n]+", unicodedata.normalize("NFKC", str(text)).lower()):
        nt = re.findall(r"[a-z]+", frag)
        for i, w in enumerate(nt):
            base = _skip_base(w)
            if base in _NOTE_SKIP_PREV and (nt[i - 1] if i else None) in _NOTE_SKIP_PREV[base]:
                continue
            if base in _NOTE_SKIP_NEXT and (nt[i + 1] if i + 1 < len(nt) else None) in _NOTE_SKIP_NEXT[base]:
                continue
            if _is_exact(w) or w.startswith(stems) or w in SPECIAL_TOKENS:
                return True
    return False


SPECIAL_TOKENS = {"hiv", "aids", "race", "neurodivergent", "neurodivergence", "adhd", "autism", "autistic"}
HEALTH_WORDS = {"health", "medical"}
# RR7-11, ADV-M07-07: a special-category word followed by one of these names a subject or an activity, not the person
# (medical_degree, criminal_law_internship, genetics_research_experience, refugee_camp_volunteering). The test is the
# word right after it, so health_condition_affecting_study is still special
# RV9-09 (M09): student, students, career, insurance and volunteer left the subject words too: "disabled_student" and
# "medical_career_break" state a personal fact. Later words allowance, grant, break, absence, exemption, claim,
# network and group keep the flag.
# RV8-02 (M08): words that can also describe the person (study, experience, system, society, club) are no longer
# subject words, and a word that names a personal fact anywhere later in the name (support, adjustments, member...)
# keeps the flag. When unsure, flag.
SUBJECT_NEXT = {"degree", "school", "studies", "research", "sector", "policy", "science", "sciences", "job",
                "role", "training", "field", "programme", "program", "course", "courses", "economics", "management",
                "law", "camp", "volunteering", "project", "projects",
                "internship", "module", "seminar", "lab", "laboratory", "department", "journalism", "advocacy"}
PERSONAL_LATER = {"status", "support", "needs", "need", "adjustment", "adjustments", "accommodation", "accommodations",
                  "condition", "conditions", "member", "membership", "leave", "diagnosis", "disclosed", "requirement",
                  "requirements", "declared", "identity", "history", "allowance", "grant", "break", "absence", "exemption",
                  "claim", "network", "group", "resident", "residents", "deferral", "bursary", "scholarship", "benefit",
                  "benefits", "applicant", "claimant", "case", "appeal", "visa", "stipend", "suspension", "extension"}
# RV11-05 (M11): the rule is now turned round. After a subject word, every later word must be a plain subject or
# activity word. Any other word (participant, interruption, beneficiary, client, withdrawal...) keeps the flag.
SUBJECT_TAIL = SUBJECT_NEXT | {"experience", "work", "placement", "skills", "and", "of", "in", "for", "year", "level",
                               "module", "modules", "outreach", "teaching", "volunteer", "volunteering", "clinic",
                               "name", "names", "university", "universities", "college", "institution", "grade",
                               "grades", "title", "subject", "major", "country", "city", "thesis", "dissertation",
                               "publication", "employer", "supervisor", "hospital", "tutor", "lecturer", "adviser",
                               "advisor", "faculty"}
# RV13-04 (M13): these words state a study fact only after a study word; after lab, course, programme or camp they can
# state the person's own treatment or status (medical_lab_results, therapy_course_end_date)
STUDY_NEXT = {"degree", "school", "studies", "research", "job", "role", "internship", "module", "seminar", "training",
              "field", "sector", "project", "projects", "volunteering",
              "department", "law", "economics", "science", "sciences", "management", "journalism", "advocacy"}
ACTIVITY_BEFORE = {"volunteer", "volunteered", "volunteering", "worked", "managed", "ran", "led", "taught",
                   "teaching", "run"}  # RV15-03: "at", "studied" and "research" state where or what the person was
STUDY_TAIL = {"code", "start", "end", "date", "result", "results", "credits", "class"}
SUBJECT_PREV = {"public", "global"}  # public_health, global_health
SPECIAL_KEYS = ("gender_identity", "trade_union", "union_member")


def _date(s, what):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ValueError(f"{what} must be YYYY-MM-DD, got {s!r}")
    return dt.date.fromisoformat(s)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return V.load_json(f)


def catalogue():
    return _load(CATALOGUE)


def _profile(p, what="profile"):
    """Schema-check against the candidate-profile contract. Missing consent is reported as a flag, not here."""
    errs = [e for e in V.validate(p, "candidate-profile") if not e.startswith("$.consent.data_storage:")]
    if errs:
        raise ValueError(f"{what} is not a valid candidate-profile: " + "; ".join(errs[:5]))
    return p


def _key(name):
    """camelCase and any separator become snake_case (ADV-M06-05): nationalId -> national_id."""
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()).strip("_")


def _id_name(k, never):
    toks = k.split("_")
    amb = ID_AMBIGUOUS & set(toks)
    return any(w in k for w in never) or bool(ID_TOKENS & set(toks)) or any(
        a in ID_OWNERS and b in ID_ENDS for a, b in zip(toks, toks[1:])) or (
        bool(amb) and (len(toks) == 1 or bool(ID_ENDS & set(toks))))


# RV8-10 (M08): an ORCID, an ISBN, a funder grant reference (EP/T012345/1) and an amount with a currency code are public
# or money, not identity numbers. A phone number or a course code still looks like an ID: when unsure, flag
# RV9-02, RV9-03 (M09): the strip is narrow on purpose. An ORCID is removed only after the word ORCID (a bare group of
# four-by-four digits is also a card number). A currency amount is removed only when it is written as money, next to a
# capital-letter code, with comma or dot thousands and no more than six digits, so a run of digits after a code is never
# swallowed. A grant reference is removed only after a funder or grant word. When unsure, the value is flagged.
_CUR = r"(?-i:GBP|USD|EUR|NGN|KES|INR|CAD|AUD|JPY|CNY|CHF|SEK|NOK|DKK|ZAR)"
_AMT = r"(?:\d{1,3}(?:[,.]\d{3}){1,4}(?:\.\d{2})?|\d{1,6}(?:\.\d{2})?)"
_STRIP = re.compile(r"https?://\S+|www\.\S+|\b10\.\d{4,9}/\S+"
                    r"|\bISBN[-: ]*[\dX][\dX -]{8,16}\b"
                    r"|\b(?:grant|award|EPSRC|UKRI|BBSRC|NERC|MRC|ERC|NSF|funding)\b(?:\s+(?:agreement|ref|reference|number|no\.?)){0,3}\W{0,3}[A-Z]{2,5}/[A-Z]\d{5,7}/\d\b"
                    r"|\b(?:grant agreement|Horizon Europe grant|ERC grant agreement)(?:\s+(?:no\.?|number))?\W{0,3}10\d{7}\b"
                    r"|\barXiv:?\s*\d{4}\.\d{4,5}(?:v\d+)?\b"
                    r"|\b" + _CUR + r" ?" + _AMT + r"(?![\d.,]*\d)|(?<![\d.,])" + _AMT + r" ?" + _CUR + r"\b", re.I)
# RV11-03, RV11-04 (M11): an ORCID is removed only when its check digit is right (ISO 7064 MOD 11-2). Up to four short
# words may stand between the word ORCID and the number. A card number labelled "ORCID" is not removed.
# RV12-08, RV12-09 (M12): only label words may stand between ORCID and the number; spaces may replace hyphens
_ORCID = re.compile(r"\bORCID\b(?:[\s\-]*(?:iD|is|number|no\.?|identifier|profile))*[\s:\-(\[,#=]*(\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{3}[\dX])\b"
                    r"|\borcid\.org/(\d{4}-\d{4}-\d{4}-\d{3}[\dX])\b", re.I)


def _orcid_ok(s):
    d = s.replace("-", "").replace(" ", "").upper()
    total = 0
    for c in d[:15]:
        total = (total + int(c)) * 2
    check = (12 - total % 11) % 11
    return d[15] == ("X" if check == 10 else str(check))


def _strip_orcid(v):
    return _ORCID.sub(lambda m: " " if _orcid_ok(m.group(1) or m.group(2)) else m.group(0), v)


_YEAR = re.compile(r"(?:19|20)\d\d")
# RR7-02/-03/-04 (M07): look in the original text, not with separators removed, so "BSc 2019-2023" stays two words
_RUN = re.compile(r"\d(?:[ \t./\\-]?\d)+")
# ADV-M07-04: letters and digits written together (AB1234567), or the UK National Insurance form (QQ 12 34 56 C).
# A short word and a number with a space between them ("by 1500000", "GBP 250 000") is not an ID
_MIXED = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,3}(\d{6,9})[A-Za-z]?(?![A-Za-z0-9])"
                    r"|(?<![A-Za-z0-9])[A-Za-z]{2} ?(\d{2} ?\d{2} ?\d{2}) ?[A-Da-d](?![A-Za-z0-9])")
# ADV-M07-05: more ID words, whole words only (not "Documented"), with "'s" allowed
_CONTEXT = re.compile(r"\b(?:passport|licen[cs]e|identity|id|ssn|nino?|insurance|permit|visa|document|card|student"
                      r"|tax|registration|reg|matric\w*|national|nhs|social security)(?:'s)?\b"
                      r"\W{0,4}(?:number|num|no|nr)?\W{0,4}[A-Za-z]{0,3}[ ./-]?(\d(?:[ ./-]?\d){5,})", re.I)


def _datelike(run):
    """All parts are years (2019-2023), or a date or date range: at least one year, other parts 1-2 digits up to 31
    (09/2019-06/2023, 01.09.2019-30.06.2023)."""
    parts = [x for x in re.split(r"[ ./\\-]", run) if x]
    years = [x for x in parts if _YEAR.fullmatch(x)]
    return bool(years) and all(_YEAR.fullmatch(x) or (len(x) <= 2 and int(x) <= 31) for x in parts)


def _id_value(v):
    """True if the value looks like an identity or document number: a run of 9 or more digits joined by spaces,
    dots, hyphens or slashes; one to three letters with 6 to 9 digits (AB1234567, QQ 12 34 56 C); or an ID word
    followed by 6 or more digits (Passport A1234567, Student ID 12345678). Years, dates, date ranges, links and
    DOIs do not count."""
    if v is None or isinstance(v, bool):
        return False
    # RV12-10 (M12): en dashes, Unicode hyphens and minus signs written inside a number count as hyphens
    v = unicodedata.normalize("NFKC", str(v)).translate({c: "-" for c in (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212)})
    v = _STRIP.sub(" ", _strip_orcid(v))  # RV8-06: no-break and thin spaces become spaces
    for m in _RUN.finditer(v):
        if len(re.sub(r"\D", "", m.group(0))) >= 9 and not _datelike(m.group(0)):
            return True
    for rx in (_MIXED, _CONTEXT):
        for m in rx.finditer(v):
            num = m.group(1) or m.group(2) if rx is _MIXED else m.group(1)
            if not _datelike(num):
                return True
    return False


def _special_name(k):
    toks = k.split("_")
    if any(x in k for x in SPECIAL_KEYS):
        return True
    for i, t in enumerate(toks):
        if t.startswith(SPECIAL_STEMS) or t in SPECIAL_TOKENS or t in HEALTH_WORDS:
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            prev = toks[i - 1] if i else None
            rest = set(toks[i + 2:])
            if (nxt in SUBJECT_NEXT and not PERSONAL_LATER & rest and (rest <= SUBJECT_TAIL or (
                    (nxt in STUDY_NEXT or rest & STUDY_NEXT) and rest <= SUBJECT_TAIL | STUDY_TAIL))) or (
                    t in HEALTH_WORDS and prev in SUBJECT_PREV):
                continue
            return True
    # RV12-04 (M12): a name that ends at one of these says what the person is (refugee_camp, religious_school)
    # RV13-05 (M13): the pair may sit at the end of a longer name (former_refugee_camp)
    if len(toks) >= 2 and toks[-2].startswith(("religio", "faith", "refugee", "asylum", "disab")) and toks[-1] in {
            "school", "camp", "programme", "program", "course", "centre", "center", "community"} and not (
            len(toks) >= 3 and (toks[-3] in ACTIVITY_BEFORE or (toks[-3] == "at" and len(toks) >= 4
                                                                 and toks[-4] in ACTIVITY_BEFORE))):  # RV14-06: volunteer_refugee_camp is an activity
        return True
    return False


def check(p, today):
    p = _profile(p)
    t = _date(today, "today")
    cat = catalogue()
    known = {f["name"]: f for f in cat["fields"]}
    flags = []

    def flag(kind, field, detail):
        flags.append({"flag": kind, "field": field, "detail": detail})

    if p["consent"].get("data_storage") is not True:
        flag("NO_CONSENT", None, "consent.data_storage is not true. Store nothing; work in the chat only")
    for name, f in sorted(p["fields"].items()):
        k = _key(name)
        if _id_name(k, cat["never_store"]):
            flag("FORBIDDEN", name, "SFI never stores identity numbers, passports, bank details or documents. "
                 "Store only the fact a document shows, and where it came from")
        elif _id_value(f["value"]) and not ("orcid" in k and not _id_value("ORCID " + str(f["value"]))):  # RV12-09
            flag("FORBIDDEN", name, "the value looks like an identity or document number (9 or more digits, "
                 "letters with 6 to 9 digits, or an ID word followed by 6 or more digits). Remove it, or rewrite it without the number")
        if f.get("note") and _id_value(f["note"]):
            flag("FORBIDDEN", name, "the note looks like it holds an identity or document number. Remove the number from the note")
        if f.get("note") and RANK.get(f["sensitivity"], 0) < RANK["SPECIAL_CATEGORY"]:
            if note_has_special_word(f["note"]):  # RV11-02, RV13-06
                flag("SENSITIVITY_LOW", name, f"stored as {f['sensitivity']}; the note suggests SPECIAL_CATEGORY. "
                     "Check with the candidate, and keep health, belief and similar facts out of notes")
        if any(w in k for w in cat["not_needed"]):
            flag("NOT_NEEDED", name, "contact details are not needed: SFI never contacts anyone. Remove unless the "
                 "candidate wants them kept")
        floor = known.get(k, {}).get("sensitivity")  # ADV-M07-06: "Citizenship" and "fundingNeed" match too
        want = floor or ("SPECIAL_CATEGORY" if _special_name(k) else None)
        if want and RANK.get(f["sensitivity"], 0) < RANK[want]:
            # RR7-01 (M07): below the catalogue's level blocks storing; a level guessed from the name only warns
            if floor:
                flag("SENSITIVITY_LOW", name, f"stored as {f['sensitivity']}; the catalogue says at least {want}. "
                     "Raise it before storing")
            else:
                flag("SENSITIVITY_LOW", name, f"stored as {f['sensitivity']}; the name suggests {want}. Check with "
                     "the candidate")
        if f["sensitivity"] == "SPECIAL_CATEGORY" or want == "SPECIAL_CATEGORY":
            flag("SPECIAL_CATEGORY", name, "keep only if the candidate raised it and chooses to keep it (a programme rule may need it); "
                 "never put it in a document without their explicit choice")
        src = f["provenance"].get("source_type")
        if src == "SFI_INFERRED":
            flag("SFI_INFERRED", name, "profile facts come from the candidate. Confirm it with them or remove it")
        if known.get(_key(name), {}).get("time_sensitive"):  # RV8-15a: "Citizenship" gets the stale check too
            try:
                age = (t - _date(f["provenance"].get("recorded_on"), f"{name}.provenance.recorded_on")).days
            except ValueError:
                age = None
            if age is not None and age > cat["stale_after_days"]:
                flag("STALE", name, f"recorded {age} days ago; re-confirm with the candidate")
    # RV11-13 (M11): history, goals and source references are stored too, so an ID number there is flagged
    for i, h in enumerate(p.get("history") or []):
        if _id_value(h.get("old_value")) or _id_value(h.get("reason")):
            flag("FORBIDDEN", f"history[{i}].{h.get('field')}", "the history holds something that looks like an identity "
                 "or document number. A normal update copies the old value into history: remove the whole record "
                 "(pack C6 §2c, option B) instead")
    for i, g in enumerate(p.get("goals") or []):
        if _id_value(g.get("text")):
            flag("FORBIDDEN", f"goals[{i}]", "the goal text looks like it holds an identity or document number")
    for name, f in sorted(p["fields"].items()):
        if _id_value((f.get("provenance") or {}).get("source_ref")):
            flag("FORBIDDEN", name, "provenance.source_ref looks like it holds an identity or document number")
    if p["fields"].get("age_18_or_over", {}).get("value") is False:
        flag("MINOR", "age_18_or_over", "the candidate is under 18. Involve a parent or guardian before storing; "
             "collect only what the task needs; store no special-category field")
    for f in cat["fields"]:
        if f["core"] and f["name"] not in p["fields"]:
            flag("MISSING_CORE", f["name"], f"not recorded. Ask: {f['ask']}")
    bad = sorted({x["flag"] for x in flags} & {"FORBIDDEN", "NO_CONSENT"})
    if any(x["flag"] == "SENSITIVITY_LOW" and "the catalogue says" in x["detail"] for x in flags):
        bad = sorted(set(bad) | {"SENSITIVITY_LOW"})
    return {"candidate_id": p.get("candidate_id"), "profile_version": p.get("profile_version"), "today": today,
            "flags": flags, "blocking": bad}


def _same(x, y):
    """Equal in value and JSON type (Python treats True == 1 and 1 == 1.0)."""
    return type(x) is type(y) and x == y or (type(x) in (int, float) and type(y) in (int, float)
                                             and not isinstance(x, bool) and not isinstance(y, bool) and x == y)


def diff(old, new):
    old, new = _profile(old, "old"), _profile(new, "new")
    problems, changes = [], []
    if old.get("candidate_id") != new.get("candidate_id"):
        problems.append(f"candidate_id differs ({old.get('candidate_id')!r} and {new.get('candidate_id')!r})")
    ov, nv = old.get("profile_version"), new.get("profile_version")
    if not isinstance(ov, int) or not isinstance(nv, int) or nv != ov + 1:
        problems.append(f"profile_version must go from {ov} to {ov + 1 if isinstance(ov, int) else '?'}; it is {nv}")
    hist = new.get("history") or []
    floors = {f["name"]: f.get("sensitivity") for f in catalogue()["fields"]}
    for name in sorted(new["fields"]):
        lvl, floor = new["fields"][name]["sensitivity"], floors.get(_key(name))
        if floor and RANK.get(lvl, 0) < RANK[floor]:
            # RR7-01 (M07): no history entry makes a level below the catalogue's acceptable
            problems.append(f"{name}: stored as {lvl}; the catalogue says at least {floor}")
    for name in sorted(set(old["fields"]) | set(new["fields"])):
        a, b = old["fields"].get(name), new["fields"].get(name)
        if a is None:
            changes.append({"field": name, "change": "ADDED", "new": b["value"]})
            continue
        if b is not None and a["sensitivity"] != b["sensitivity"]:
            # RR7-01 (M07): check the sensitivity of every field in both versions, whether or not its value changed
            changes.append({"field": name, "change": "SENSITIVITY", "old": a["sensitivity"], "new": b["sensitivity"]})
            # ADV-M07-02: special-category data is never lowered in place. If the candidate says it is not
            # special-category data, remove the field and add a new one, which is shown to them as removed and added
            if a["sensitivity"] == "SPECIAL_CATEGORY" and b["sensitivity"] != "SPECIAL_CATEGORY":
                problems.append(f"{name}: SPECIAL_CATEGORY lowered to {b['sensitivity']}. SFI does not lower "
                                "special-category data; remove the field with the candidate's confirmation instead")
            # ADV-M06-02: a lower sensitivity needs the candidate's reason on record, like a changed value
            elif RANK.get(b["sensitivity"], 0) < RANK.get(a["sensitivity"], 0) and not [
                    h for h in hist if h.get("field") == name and h.get("changed_on") == new.get("updated_on")
                    and str(h.get("reason", "")).strip()]:
                problems.append(f"{name}: sensitivity lowered from {a['sensitivity']} to {b['sensitivity']} without "
                                f"a history entry dated {new.get('updated_on')} giving the candidate's reason")
        if b is not None and (a.get("since"), a.get("until")) != (b.get("since"), b.get("until")):
            # SP-11 (M08): a changed start or end date is a change the candidate confirms, like a changed value
            changes.append({"field": name, "change": "DATES", "old": [a.get("since"), a.get("until")],
                            "new": [b.get("since"), b.get("until")]})
        if b is not None and (a.get("note") or None) != (b.get("note") or None):
            # SK-18 (M10): a changed note is shown to the candidate like a changed value
            changes.append({"field": name, "change": "NOTE", "old": a.get("note"), "new": b.get("note")})
        if b is None:
            kind = "REMOVED"
        elif _same(a["value"], b["value"]) is False:
            kind = "CHANGED"
        else:
            continue
        changes.append({"field": name, "change": kind, "old": a["value"], "new": None if b is None else b["value"]})
        ok = [h for h in hist if h.get("field") == name and _same(h.get("old_value"), a["value"])
              and h.get("changed_on") == new.get("updated_on") and str(h.get("reason", "")).strip()]
        if not ok:
            problems.append(f"{name}: {kind.lower()} without a history entry giving its old value "
                            f"({a['value']!r}), changed_on {new.get('updated_on')} and a reason (FR-A3)")
    # ADV-M07-06: a removed field whose value comes back under another name keeps its level
    gone = {n: f for n, f in old["fields"].items() if n not in new["fields"]}
    for n, f in new["fields"].items():
        if n in old["fields"]:
            continue
        for g, of in gone.items():
            if _same(of["value"], f["value"]) and RANK.get(f["sensitivity"], 0) < RANK.get(of["sensitivity"], 0):
                problems.append(f"{n}: has the value of removed field {g} but a lower level ({f['sensitivity']}, was "
                                f"{of['sensitivity']}). Keep the old level")
    confirm = [c for c in changes if c["change"] in ("CHANGED", "REMOVED", "DATES", "NOTE")
               or (c["change"] == "SENSITIVITY" and RANK.get(c["new"], 0) < RANK.get(c["old"], 0))]
    return {"candidate_id": new.get("candidate_id"), "from_version": ov, "to_version": nv, "changes": changes,
            "confirm_with_candidate": confirm, "problems": problems,
            "note": "Show each changed or removed value next to the old one and ask which is right before storing "
                    "(pack C6 §2b). Store with sfi_store.py put; it keeps the old version"}


def readback(p):
    p = _profile(p)
    lines = [f"Your profile (version {p.get('profile_version')}, updated {p.get('updated_on')}). Please check each line."]
    for level in ("NORMAL", "SENSITIVE", "SPECIAL_CATEGORY"):
        rows = [(n, f) for n, f in sorted(p["fields"].items()) if f["sensitivity"] == level]
        if rows:
            lines.append({"NORMAL": "Facts:", "SENSITIVE": "Sensitive facts:",
                          "SPECIAL_CATEGORY": "Special-category facts (kept only because you chose to):"}[level])
            for n, f in rows:
                pv = f["provenance"]
                src = {"CANDIDATE_STATED": "you told me", "CANDIDATE_DOCUMENT": "from your document",
                       "OFFICIAL_SOURCE": "official source", "SECONDARY_SOURCE": "secondary source",
                       "SFI_INFERRED": "SFI inferred this: please confirm or correct"}.get(pv.get("source_type"), "?")
                when = ""
                if f.get("since") or f.get("until"):  # SP-11 (M08)
                    when = f", since {f['since']}" if f.get("since") and not f.get("until") else (
                        f", {f.get('since') or '?'} to {f['until']}" if f.get("until") else "")
                val = "not known" if f["value"] is None else f["value"]  # SK-19 (M10): never print "None"
                nt = f", your note: {f['note']}" if f.get("note") else ""  # SK-18 (M10)
                lines.append(f"  - {n.replace('_', ' ')}: {val}{when}{nt} ({src}, {pv.get('recorded_on')})")
    for g in p.get("goals") or []:
        lines.append(f"Goal ({g['horizon'].lower()}): {g['text']}")
    # M07 slice P4: say which core facts are not recorded, so the candidate sees the gaps too
    gaps = [f["name"].replace("_", " ") for f in catalogue()["fields"] if f["core"] and f["name"] not in p["fields"]]
    if gaps:
        lines.append("Not given yet (left blank, never guessed): " + ", ".join(gaps))
    lines.append("Tell me anything that is wrong or missing. Nothing is stored until you say it is right.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Profile helper for modes 6 and 7 (read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("catalogue")
    c.add_argument("--all", action="store_true")
    c.add_argument("--format", choices=("text", "json"), default="text")
    k = sub.add_parser("check")
    k.add_argument("--file", required=True)
    k.add_argument("--today", required=True)
    k.add_argument("--format", choices=("text", "json"), default="text")
    d = sub.add_parser("diff")
    d.add_argument("--old", required=True)
    d.add_argument("--new", required=True)
    d.add_argument("--format", choices=("text", "json"), default="text")
    r = sub.add_parser("readback")
    r.add_argument("--file", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "catalogue":
            cat = catalogue()
            rows = [f for f in cat["fields"] if a.all or f["core"]]
            if a.format == "json":
                print(json.dumps(rows, indent=1))
            else:
                for i, f in enumerate(rows, 1):
                    print(f"{i}. {f['ask']}  [{f['name']}; {f['sensitivity']}{'' if f['core'] else '; only if needed'}]")
            return 0
        if a.cmd == "readback":
            print(readback(_load(a.file)))
            return 0
        if a.cmd == "check":
            res = check(_load(a.file), a.today)
            code = 1 if res["blocking"] else 0
        else:
            res = diff(_load(a.old), _load(a.new))
            code = 1 if res["problems"] else 0
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.format == "json":
        print(json.dumps(res, indent=1))
    elif a.cmd == "check":
        for f in res["flags"]:
            print(f"{f['flag']}: {f['field'] or '-'}: {f['detail']}")
        print("BLOCKING: " + (", ".join(res["blocking"]) or "none"))
    else:
        for ch in res["changes"]:
            print(f"{ch['change']}: {ch['field']}: {ch.get('old', '')!r} -> {ch.get('new')!r}")
        for pr in res["problems"]:
            print(f"PROBLEM: {pr}")
        print(res["note"])
    return code


if __name__ == "__main__":
    sys.exit(main())
