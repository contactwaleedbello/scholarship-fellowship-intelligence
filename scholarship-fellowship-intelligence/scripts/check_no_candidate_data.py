#!/usr/bin/env python3
"""Build check: fail if the skill folder holds anything that looks like real candidate data (NFR-3).

Usage:  python3 -I check_no_candidate_data.py [--skill-dir DIR] [--format text|json]

It flags:
  1. Store files: profile.json, evidence-ledger.json, assistance-log.jsonl, tracker.json, .sfi-data.
  2. Document and image files (pdf, doc, docx, odt, rtf, jpg, jpeg, png, heic, tif, tiff, gif, webp, zip).
     Passports, transcripts and certificates usually arrive in these formats.
  3. JSON records holding a candidate_id that does not start with "synth-". Synthetic test
     candidates must use the synth- prefix.
  4. Email addresses outside reserved example domains (example.com/.org/.net, *.example, *.test,
     *.invalid) and noreply addresses.
  5. Any .history folder, which only the data store creates.
  6. Any symbolic link: the scan does not enter a linked folder, so a link could hide data (M08-2). This holds
     for a link named __pycache__ too, and a non-.pyc file inside a __pycache__ folder is a finding (M09, RV9-05).
  7. Any entry that is not a regular file (a named pipe, a device, a socket): it is reported, never opened (M09, RV9-17).

A clean result is not proof that no personal data is present. It only shows these patterns were absent.
Exit codes: 0 clean, 1 found, 2 usage error.
"""
import argparse
import json
import os
import stat
import re
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder

STORE_FILES = {"profile.json", "evidence-ledger.json", "assistance-log.jsonl", "tracker.json", ".sfi-data"}
DOC_EXT = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff",
           ".gif", ".webp", ".zip"}
TEXT_EXT = {".py", ".md", ".json", ".jsonl", ".txt", ".html", ".htm", ".csv", ".yaml", ".yml"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
RESERVED = re.compile(r"(^|\.)(example\.(com|org|net)|example|test|invalid)$", re.I)
CAND_ID = re.compile(r'"candidate_id"\s*:\s*"([^"]*)"')
SKIP_DIRS = {"__pycache__"}


def scan(skill_dir):
    found = []
    for dirpath, dirnames, filenames in os.walk(skill_dir):
        # RV9-05: a link is a finding even when its name is on the skip list. A real __pycache__ is entered, and
        # only .pyc files are allowed in it (below). A named pipe or a device is a finding, never opened (RV9-17).
        for d in sorted(dirnames):
            if d in SKIP_DIRS and os.path.islink(os.path.join(dirpath, d)):
                found.append((os.path.relpath(os.path.join(dirpath, d), skill_dir),
                              "a link to a folder (its contents are not scanned)"))
        dirnames[:] = sorted(d for d in dirnames if not os.path.islink(os.path.join(dirpath, d)) or d not in SKIP_DIRS)
        rel_dir = os.path.relpath(dirpath, skill_dir)
        if ".history" in rel_dir.split(os.sep):
            found.append((rel_dir, "a .history folder (created only by the data store)"))
        for d in dirnames:  # M08-2: the walk does not enter a linked folder, so a link is itself a finding
            if os.path.islink(os.path.join(dirpath, d)) and d not in SKIP_DIRS:
                found.append((os.path.relpath(os.path.join(dirpath, d), skill_dir),
                              "a link to a folder (its contents are not scanned)"))
        for n in sorted(filenames):
            p = os.path.join(dirpath, n)
            rel = os.path.relpath(p, skill_dir)
            ext = os.path.splitext(n)[1].lower()
            if os.path.islink(p):
                found.append((rel, "a link (a skill folder holds real files only)"))
                continue
            if not stat.S_ISREG(os.lstat(p).st_mode):  # RV9-17: opening a named pipe would hang
                found.append((rel, "not a regular file (a pipe, device or socket)"))
                continue
            if os.path.basename(dirpath) in SKIP_DIRS and os.path.splitext(n)[1].lower() != ".pyc":
                found.append((rel, "a file other than .pyc inside a cache folder"))
                continue
            if n in STORE_FILES:
                found.append((rel, "data-store file name"))
            if ext in DOC_EXT:
                found.append((rel, f"document or image file ({ext})"))
                continue
            if ext == ".pyc":
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError) as exc:
                found.append((rel, f"unreadable or binary file ({type(exc).__name__})"))
                continue
            if ext not in TEXT_EXT:
                found.append((rel, f"unexpected file type ({ext or 'no extension'}): a skill folder holds only "
                                   "code, docs and JSON"))
            for cid in sorted(set(CAND_ID.findall(text))):
                if not cid.startswith("synth-"):
                    found.append((rel, f"candidate_id {cid!r} lacks the synth- prefix"))
            for m in EMAIL.finditer(text):
                addr = m.group(0)
                if RESERVED.search(m.group(1)) or addr.lower().startswith("noreply@"):
                    continue
                found.append((rel, f"email address {addr}"))
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skill-dir", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.skill_dir):
        print(f"error: {a.skill_dir} is not a folder", file=sys.stderr)
        return 2
    found = scan(a.skill_dir)
    if a.format == "json":
        print(json.dumps({"clean": not found, "found": [{"path": p, "reason": r} for p, r in found]}, indent=1))
    else:
        for p, r in found:
            print(f"FOUND: {p}: {r}")
        print("CLEAN: no candidate-data patterns found" if not found else f"FAILED: {len(found)} item(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
