#!/usr/bin/env python3
"""Find the citations in a document and check that each DOI and link exists (FR-G7; mode 14). Standard library only.

Usage:
  sfi_citations.py extract (--bundle BUNDLE.json | --file TEXT [--file TEXT ...]) [--format text|json]
  sfi_citations.py check --bundle BUNDLE.json --out DIR --today YYYY-MM-DD [--min-interval SECONDS]

extract  Lists every DOI, web link and author-year citation ("(Okafor, 2021)", "Okafor et al. (2021)") with its
         document and line. No network.
check    For each DOI and https link in the bundle's documents, one request with sfi_fetch.py (robots.txt, rate
         limit, no bypass; pages saved to DIR, never the skill folder):
           DOI   https://doi.org/api/handles/<DOI>: resolved if the DOI is registered, not resolved if the
                 answer is "not found" (404)
           link  resolved if the page opens (200), not resolved if it answers 404 or 410
         Anything else (robots refusal, block, network error, http-only link) is NOT_CHECKED: it is left out of
         `citations`, so G5 stays HOLD until the candidate opens it in their own browser (or
         gives their copy) and the result is recorded. Never open it with another tool.
         Prints {citation_scan, citations, not_checked, author_year} to paste into the gate bundle.

What this does not do: it never checks that a source says what the document claims it says. That is review
work (RV1 and RV4, review-protocol.md): open the source, find the passage, and record it. Author-year
citations have no link to check: match each one to a reference with a DOI or link, or to the candidate's copy.

Exit codes: 0 done (check: every DOI and link resolved); 1 check: a citation did not resolve or was not
checked; 2 bad input.
"""
import argparse
import bisect
import json
import os
import re
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sfi_fetch as F  # noqa: E402

# ADV-M06-03: a DOI or link may be broken at a line break; the pieces are joined.
# RR7-06, ADV-M07-01 (M07): a line break counts as part of a link after / - _ = & % # (not after a full stop or ?),
# when the next line starts in lower case or a digit, is not a new link, and is not a numbered list item ("12. ").
# "https://a.org/reports/" then "https://b.org/x", "Retrieved 2021" or "12. Okafor" on the next line are not joined;
# "annual-" then "report", and "reports/" then "fakestudy", are, so the whole cited link is checked.
_PIECE = r"[^\s<>\"'\]]"
_CONT = (r"(?:(?<=[/\-_=&%#])\n(?!(?i:https?://|www\.))(?!\d+[.)](?:\s|$))(?=(?-i:[a-z0-9%~]))"
         + _PIECE + r"+)*")
DOI = re.compile(r"\b(10\.\d{4,9}/(?:\n(?=\S))?[^\s\"<>]+" + _CONT + ")", re.I)
URL = re.compile(r"(?<![A-Za-z0-9_])https?://" + _PIECE + "+" + _CONT, re.I)
# ADV-M06-03: links with no scheme: www. links, and a domain with a path (as G12's LINK)
WWW = re.compile(r"(?<![\w./@-])www\." + _PIECE + "+" + _CONT, re.I)
# RR7-16 (M07): file and code endings (node.js/express) are not hosts. None of these is a real top-level domain.
FILE_EXT = r"(?:pdf|docx?|txt|rtf|odt|xlsx?|csv|pptx?|jpe?g|png|gif|zip|json|md|js|ts|css|html?|xml|ya?ml|ipynb|exe)"
_FILE_END = re.compile(FILE_EXT, re.I)
# ADV-M07-08: combining marks (Devanagari vowel signs and similar) are part of a label. Built from the Unicode tables.
_MARK_RANGES = []
# RV8-11 (M08): planes 0 to 3 and the variation selectors in plane 14, so rare scripts (Chakma) count too
for _c in list(range(0x300, 0x40000)) + list(range(0xE0000, 0xE0200)):
    if unicodedata.category(chr(_c)) in ("Mn", "Mc"):
        if _MARK_RANGES and _MARK_RANGES[-1][1] == _c - 1:
            _MARK_RANGES[-1][1] = _c
        else:
            _MARK_RANGES.append([_c, _c])
MARKS = "".join(f"\\U{a:08x}" if a == b else f"\\U{a:08x}-\\U{b:08x}" for a, b in _MARK_RANGES)
LABEL = r"(?:[^\W_]|-|[" + MARKS + r"])+"
ENDING = r"((?:[^\W\d_]|[" + MARKS + r"]){2,24})"
# RR7-07 (M07): labels may be any case and script (Example.org/x, bücher.de/x, пример.рф/x, 例子.中国/x); an ending
# with capitals must be all lower case, so "B.Sc/BEng" and "St.Andrews/Edinburgh" are not links (G12 HOLDs those)
BARE = re.compile(r"(?<![\w@./" + MARKS + r"-])" + LABEL + r"(?:\." + LABEL + r")*\." + ENDING + "/" + _PIECE + "*" + _CONT)
# RR7-07/-09, ADV-M07-08: an IPv4 address is a link when each part is 0-255 and it has a port, or a path that does
# not start with a digit ("203.0.113.5/report", "203.0.113.5:8080"); "sections 2.1.3.4/2.1.3.5" is not
IPV4 = re.compile(r"(?<![\w.])((?:\d{1,3}\.){3}\d{1,3})(?!\d|\.\d)(:\d{1,5})?(/" + _PIECE + "*" + _CONT + ")?")


def host_ending_ok(end):
    """A bare domain's ending counts if it has no capitals (scripts without case count, ADV-M07-08) and is not a file
    or code ending."""
    return end == end.lower() and not _FILE_END.fullmatch(end)


def ipv4_ok(addr, port, path):
    path = path or ""
    return all(int(x) <= 255 for x in addr.split(".")) and (bool(port) or (len(path) > 1 and not path[1].isdigit()))


TRAIL = ".,;:)]}'\"”’。，、；：！？」』》"
CUT = re.compile("[，。、；：！？）」』》“”「『《（]|(?<=[’‘”])\u2014|\u2014(?=\\s|$)|(?<![\u0400-\u04ff])[’‘](?=[\u0400-\u04ff\u0e00-\u0e7f\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef])")  # RV11-06: an em dash inside a path, or a curly quote before an accented letter, stays  # RV10-06: an em dash, or a curly single quote before non-ASCII text, ends a link  # RV9-15: a single curly quote is cut only by TRAIL, at the end  # RV8-07: no real link holds these; text after one is not part of it
NAME = r"[A-Z][A-Za-z'’\-]+"
# M09 (SK-9): an organisation as author, in brackets: "(Harbour Authority, 2026)", "(Department for Transport, 2021)".
# Two to six capitalised words, with small joining words allowed between them. The narrative form stays person-style only.
ORG = rf"{NAME}(?:\s+(?:(?:of|for|the|and|on|&)\s+)*{NAME}){{1,5}}"
AUTHOR_YEAR = re.compile(
    rf"\((?!(?:In|On|Since|By|From|See|Figure|Fig|Table|Section|Chapter|January|February|March|April|May|June|July|August|September|October|November|December)\b)({ORG}),? ((?:19|20)\d\d[a-z]?)(?:[;,][^)]*)?\)"
    rf"|\(({NAME}(?: et al\.?| (?:and|&) {NAME})?),? ((?:19|20)\d\d[a-z]?)(?:[;,][^)]*)?\)"
    rf"|\b({NAME}(?: et al\.?| (?:and|&) {NAME})?) \(((?:19|20)\d\d[a-z]?)\)")
DOI_HOSTS = {"doi.org", "dx.doi.org", "www.doi.org"}
BY = "sfi_citations.py"


def _trim(s):
    s = CUT.split(s, 1)[0]
    while True:  # RV10-06: a possessive may be followed by punctuation (x’s.), so trim both until nothing changes
        before = s
        s = re.sub(r"[’‘]s$", "", s)  # RV9-15: a possessive right after a link (x’s) is cut; inside a path it stays
        while s and s[-1] in TRAIL:
            if s[-1] == ")" and s.count("(") >= s.count(")"):
                break  # keep a balanced closing bracket, e.g. 10.1016/S0140-6736(20)30183-5
            s = s[:-1]
        if s == before:
            return s


def norm_doi(d):
    return _trim(d).lower()  # DOIs are case-insensitive


def find(text):
    """Return [(kind, key, line)] for DOIs, links and author-year citations, in order, without duplicates."""
    out, seen = [], set()
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # RV8-08: a Windows line break must not defeat the join

    def add(kind, key, line):
        if key and (kind, key) not in seen:
            seen.add((kind, key))
            out.append((kind, key, line))

    # RR7-12 (M07): line numbers and taken spans by binary search, so many links stay fast
    nl = [i for i, ch in enumerate(text) if ch == "\n"]

    def line(pos):
        return bisect.bisect_left(nl, pos) + 1

    starts, spans = [], []  # spans already counted, kept sorted and disjoint

    def free(m):
        i = bisect.bisect_left(starts, m.end())
        return i == 0 or spans[i - 1][1] <= m.start()

    def take(m):
        i = bisect.bisect_left(starts, m.start())
        starts.insert(i, m.start())
        spans.insert(i, m.span())

    for m in DOI.finditer(text):
        add("DOI", norm_doi(m.group(1).replace("\n", "")), line(m.start()))
    for m in URL.finditer(text):
        take(m)
        u = _trim(m.group(0).replace("\n", ""))
        host = (urllib.parse.urlsplit(u).hostname or "").lower()
        if host not in DOI_HOSTS:  # a doi.org link is already counted as its DOI
            add("URL", u, line(m.start()))
    for rx in (WWW, BARE, IPV4):
        for m in rx.finditer(text):
            if not free(m) or DOI.match(m.group(0)):
                continue
            if rx is BARE and not host_ending_ok(m.group(1)):
                continue
            if rx is IPV4 and not ipv4_ok(m.group(1), m.group(2), m.group(3)):
                continue
            take(m)
            u = "https://" + _trim(m.group(0).replace("\n", ""))
            host = (urllib.parse.urlsplit(u).hostname or "").lower()
            if host not in DOI_HOSTS:
                add("URL", u, line(m.start()))
    for n, row in enumerate(text.splitlines(), 1):
        for m in AUTHOR_YEAR.finditer(row):
            g = m.groups()
            who, year = next((g[i], g[i + 1]) for i in (0, 2, 4) if g[i])
            add("AUTHOR_YEAR", f"{who} {year}", n)
    return out


def keys(text):
    """The DOI and link keys in a piece of text (used by G5 to match documents against the citations list)."""
    return {(k, v) for k, v, _ in find(text) if k in ("DOI", "URL")}


def _docs(a):
    if a.bundle:
        with open(a.bundle, encoding="utf-8") as f:
            b = json.load(f)
        docs = b.get("documents")
        if not isinstance(docs, list) or not all(isinstance(d, dict) and isinstance(d.get("text"), str)
                                                 and isinstance(d.get("document_id"), str) for d in docs):
            raise ValueError("bundle.documents must be [{document_id, text}]")
        return [(d["document_id"], d["text"]) for d in docs]
    out = []
    for p in a.file:
        with open(p, encoding="utf-8") as f:
            out.append((os.path.basename(p), f.read()))
    return out


def extract(docs):
    rows = []
    for doc_id, text in docs:
        for kind, key, line in find(text):
            rows.append({"citation": key, "kind": kind, "document_id": doc_id, "line": line})
    return rows


def _check_one(kind, key, out_dir, gap, fetch):
    """Return (resolved, status, message). resolved is True, False or None (not checked)."""
    if kind == "URL" and not key.lower().startswith("https://"):
        return None, "NOT_HTTPS", "http-only link: SFI fetches HTTPS only. Open it yourself and record the result"
    target = f"https://doi.org/api/handles/{urllib.parse.quote(key, safe='/')}" if kind == "DOI" else key
    try:
        r = fetch(target, out_dir, min_interval=gap)
    except F.Stop as e:
        if e.status == "NOT_FOUND":
            return False, e.status, e.message
        return None, e.status, e.message
    if kind == "DOI":
        try:
            with open(os.path.join(out_dir, r["saved_as"]), encoding="utf-8") as f:
                code = json.load(f).get("responseCode")
        except (OSError, ValueError, AttributeError):
            return None, "UNREADABLE", "The DOI service answer could not be read"
        if code == 1:
            return True, "REGISTERED", "DOI registered"
        if code == 100:
            return False, "NOT_FOUND", "DOI not registered"
        return None, "UNCLEAR", f"DOI service answered responseCode {code!r}"
    return True, "OPENED", f"opened ({r['status']})"


def check(docs, out_dir, today, gap=F.MIN_GAP, fetch=None):
    fetch = fetch or F.fetch
    if F._inside_skill(out_dir):
        raise ValueError("Do not save fetched pages inside the skill folder")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", today or ""):
        raise ValueError("--today must be YYYY-MM-DD")
    rows = extract(docs)
    cites, not_checked, done = [], [], {}
    for r in rows:
        if r["kind"] == "AUTHOR_YEAR" or r["citation"] in done:
            continue
        resolved, status, msg = _check_one(r["kind"], r["citation"], out_dir, gap, fetch)
        done[r["citation"]] = resolved
        if resolved is None:
            not_checked.append({"citation": r["citation"], "status": status, "message": msg})
        else:
            cites.append({"citation": r["citation"], "resolved": resolved, "checked_on": today})
    ay = [{"citation": r["citation"], "document_id": r["document_id"], "line": r["line"]}
          for r in rows if r["kind"] == "AUTHOR_YEAR"]
    return {"citation_scan": {"checked_on": today, "by": BY}, "citations": cites, "not_checked": not_checked,
            "author_year": ay,
            "note": "Existence only. Review must open each source and confirm it supports its claim (FR-G7). "
                    "NOT_CHECKED items are left out of citations, so G5 stays HOLD until you add a result"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find citations; check DOIs and links exist (FR-G7).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    g = e.add_mutually_exclusive_group(required=True)
    g.add_argument("--bundle")
    g.add_argument("--file", action="append")
    e.add_argument("--format", choices=("text", "json"), default="text")
    c = sub.add_parser("check")
    c.add_argument("--bundle", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--today", required=True)
    c.add_argument("--min-interval", type=float, default=F.MIN_GAP)
    a = ap.parse_args(argv)
    if a.cmd == "check":
        a.file = None
    try:
        docs = _docs(a)
        if a.cmd == "extract":
            rows = extract(docs)
            if a.format == "json":
                print(json.dumps(rows, indent=1))
            else:
                for r in rows:
                    print(f"{r['kind']}: {r['citation']}  ({r['document_id']}, line {r['line']})")
                print(f"{len(rows)} citation(s). Author-year ones need a matching reference; review checks support.")
            return 0
        F.check_gap(a.min_interval)
        res = check(docs, a.out, a.today, a.min_interval)
    except F.Stop as e:
        print(f"error: {e.message}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=1))
    return 1 if res["not_checked"] or any(not c["resolved"] for c in res["citations"]) else 0


if __name__ == "__main__":
    sys.exit(main())
