#!/usr/bin/env python3
"""Manage the SFI candidate data folder (default ~/sfi-data). Standard library only. No network.

The data folder holds sensitive personal data. This script:
  - refuses any data folder inside a skill folder (an ancestor holds SKILL.md) or inside a
    git repository (an ancestor holds .git). There is no override (NFR-3, Q-04).
  - refuses the home folder itself and the file-system root.
  - refuses a data folder that holds any symlink, and any write that resolves outside the folder.
  - creates folders as 0700 and files as 0600.
  - validates every record against its contract before writing. Invalid records are refused.
  - never loses a past value: a replaced record is copied to .history/ first (FR-A3).
  - writes atomically (temp file, then rename).

Usage:
  sfi_store.py init    [--root R] --candidate-consent
  sfi_store.py check   [--root R]                       is R an allowed data folder?
  sfi_store.py put     [--root R] --contract C --file F [--candidate ID] [--replace]
  sfi_store.py get     [--root R] --contract C --key K [--candidate ID]
  sfi_store.py list    [--root R] [--candidate ID]
  sfi_store.py export  [--root R] --candidate ID --out FILE [--force]
                       (refused inside a skill folder or git repository; delete does not remove exports)
  sfi_store.py import  [--root R] --file EXPORT.json --candidate-consent [--replace]
                       (reads a file made by export; needs an initialised folder and the candidate's yes)
  sfi_store.py delete  [--root R] --candidate ID --confirm ID

put rules:
  candidate-profile   profile_version must be 1 for a new profile, or exactly old+1. Old copy kept.
  evidence-entry      upsert by evidence_id in the candidate's ledger; a changed entry needs --replace.
  source-entry        upsert by source_id in sources/source-ledger.json; a change needs --replace.
  assistance-log-entry  append-only; a repeated entry_id is refused.
  review-finding, gate-report  need --candidate (these contracts carry no candidate id).
  any other record    an existing file is replaced only with --replace.

get keys (M07 SP-07, ADV-M07-13):
  candidate-profile       --key <candidate_id>
  evidence-entry          --candidate ID --key <evidence_id>, or --key all for the whole ledger
  assistance-log-entry    --candidate ID --key all (the whole log; the key is not used)
  source-entry            --key <source_id>, or --key all
  opportunity, ai-use-policy             --key <opportunity_id>/<cycle>
  eligibility, fit-result, tracker-entry --key <opportunity_id>/<cycle> --candidate ID
  rubric                  --key <rubric_id>
  gate-report             --key <artifact_id> [--candidate ID]

import rules (CC-245):
  - All or nothing. Every file in the export is checked first; one bad file refuses the whole import.
  - Only known candidate files are read (profile, evidence ledger, assistance log, eligibility, fit, tracker,
    gate reports, review findings). Each record is checked against its contract and must belong to the
    exported candidate and to the path it sits at. History copies (.history) are skipped.
  - An existing candidate with the same id is refused unless --replace. With --replace the old folder is kept
    under .import-backup/ in the data folder.
  - Programme records (opportunities, policies, rubrics, sources) are not part of an export. They hold no
    personal data and can be fetched again.

Exit codes: 0 ok, 1 refused or invalid, 2 usage error.
"""
import argparse
import datetime as dt
import io
import json
import os
import re
import shutil
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfi_validate as V  # noqa: E402

SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
SKILL_FOLDER = os.path.realpath(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOP_DIRS = ["candidates", "opportunities", "policies", "rubrics", "sources"]
MARKER = ".sfi-data"


class Refused(Exception):
    pass


def default_root():
    return os.path.join(os.path.expanduser("~"), "sfi-data")


def _ancestors(path):
    p = path
    while True:
        yield p
        parent = os.path.dirname(p)
        if parent == p:
            return
        p = parent


def check_root(root):
    """Return the real path of an allowed data folder, or raise Refused with the reason."""
    real = os.path.realpath(os.path.expanduser(root))
    home = os.path.realpath(os.path.expanduser("~"))
    if real in ("/", home):
        raise Refused(f"{real} is the root or home folder. Use a dedicated folder such as ~/sfi-data")
    if real == SKILL_FOLDER or real.startswith(SKILL_FOLDER + os.sep):
        raise Refused(f"{real} is inside the SFI skill folder")
    for a in _ancestors(real):
        if os.path.exists(os.path.join(a, "SKILL.md")):
            raise Refused(f"{real} is inside a skill folder ({a} holds SKILL.md)")
        if os.path.exists(os.path.join(a, ".git")):
            raise Refused(f"{real} is inside a git repository ({a} holds .git)")
    return real


def _safe(name, what):
    if not isinstance(name, str) or not SAFE_NAME.fullmatch(name) or ".." in name:
        raise Refused(f"{what} {name!r} cannot be used in a file path")
    return name


_ACTIVE_ROOT = []   # real path of the data folder in use; set by _require_init and init


def _inside_root(path):
    """Refuse a path whose real location is outside the data folder in use (for example via a symlink)."""
    if not _ACTIVE_ROOT:
        return
    root = _ACTIVE_ROOT[-1]
    real = os.path.realpath(path)
    if real != root and not real.startswith(root + os.sep):
        raise Refused(f"{path} resolves to {real}, outside the data folder {root}. Symlinks are not allowed")


def _no_symlinks(root):
    """Refuse a data folder that holds any symlink: one could send candidate data into a repository."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for n in dirnames + filenames:
            if os.path.islink(os.path.join(dirpath, n)):
                raise Refused(f"{os.path.join(dirpath, n)} is a symlink. The data folder may not hold symlinks")


def _mkdir(path):
    # Python applies `mode` only to the last folder, so create each missing parent as 0700 too (CC-245).
    missing, q = [], os.path.dirname(path)
    while q and not os.path.exists(q) and q != os.path.dirname(q):
        missing.append(q)
        q = os.path.dirname(q)
    for q in reversed(missing):
        os.mkdir(q, 0o700)
    os.makedirs(path, mode=0o700, exist_ok=True)
    _inside_root(path)


def _atomic_write(path, text):
    _mkdir(os.path.dirname(path))
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _keep_history(path):
    """Copy an existing file to .history/ before it changes."""
    if not os.path.exists(path):
        return None
    hist = os.path.join(os.path.dirname(path), ".history")
    _mkdir(hist)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dest = os.path.join(hist, f"{os.path.basename(path)}.{stamp}")
    shutil.copy2(path, dest)
    os.chmod(dest, 0o600)
    return dest


def _read(path):
    with open(path, encoding="utf-8") as f:
        return V.load_json(f)


def _dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def _require_init(root):
    if not os.path.isfile(os.path.join(root, MARKER)):
        raise Refused(f"{root} is not an initialised SFI data folder. Run init first, with the candidate's consent")
    _ACTIVE_ROOT[:] = [os.path.realpath(root)]
    _no_symlinks(root)


def _cand_dir(root, cid):
    return os.path.join(root, "candidates", _safe(cid, "candidate id"))


def _app_dir(root, rec):
    return os.path.join(_cand_dir(root, rec["candidate_id"]), "applications",
                        _safe(rec["opportunity_id"], "opportunity id"), _safe(rec["cycle"], "cycle"))


def target(root, contract, rec, candidate=None):
    """Where a record lives. Returns (path, kind) with kind file | list:<key> | jsonl."""
    if contract == "candidate-profile":
        return os.path.join(_cand_dir(root, rec["candidate_id"]), "profile.json"), "file"
    if contract == "evidence-entry":
        return os.path.join(_cand_dir(root, rec["candidate_id"]), "evidence-ledger.json"), "list:evidence_id"
    if contract == "assistance-log-entry":
        return os.path.join(_cand_dir(root, rec["candidate_id"]), "assistance-log.jsonl"), "jsonl"
    if contract == "eligibility":
        return os.path.join(_app_dir(root, rec), "eligibility.json"), "file"
    if contract == "fit-result":
        return os.path.join(_app_dir(root, rec), "fit.json"), "file"
    if contract == "tracker-entry":
        return os.path.join(_app_dir(root, rec), "tracker.json"), "file"
    if contract == "opportunity":
        return os.path.join(root, "opportunities", _safe(rec["opportunity_id"], "opportunity id"),
                            _safe(rec["cycle"], "cycle") + ".json"), "file"
    if contract == "ai-use-policy":
        return os.path.join(root, "policies", _safe(rec["opportunity_id"], "opportunity id"),
                            _safe(rec["cycle"], "cycle") + "-ai-use.json"), "file"
    if contract == "rubric":
        return os.path.join(root, "rubrics", _safe(rec["rubric_id"], "rubric id") + ".json"), "file"
    if contract == "source-entry":
        return os.path.join(root, "sources", "source-ledger.json"), "list:source_id"
    if contract in ("review-finding", "gate-report"):
        if not candidate:
            raise Refused(f"{contract} records carry no candidate id. Pass --candidate")
        art = os.path.join(_cand_dir(root, candidate), "artifacts", _safe(rec["artifact_id"], "artifact id"))
        if contract == "gate-report":
            return os.path.join(art, "gate-report.json"), "file"
        return os.path.join(art, "findings", _safe(rec["finding_id"], "finding id") + ".json"), "file"
    raise Refused(f"unknown contract {contract!r}")


def put(root, contract, rec, candidate=None, replace=False):
    _require_init(root)
    errors = V.validate(rec, contract)
    if errors:
        raise Refused("record is invalid: " + "; ".join(errors))
    if contract == "candidate-profile" and not rec["consent"]["data_storage"]:
        raise Refused("the profile does not record the candidate's consent to storage")
    if candidate is not None and contract not in ("review-finding", "gate-report"):
        if rec.get("candidate_id") not in (None, candidate):
            raise Refused("--candidate does not match the record's candidate_id")
    if contract not in ("candidate-profile", "opportunity", "ai-use-policy", "rubric", "source-entry"):
        cid = rec.get("candidate_id", candidate)
        if not os.path.isfile(os.path.join(_cand_dir(root, cid), "profile.json")):
            raise Refused(f"no stored profile for candidate {cid!r}. Store the profile (with consent) first")
    path, kind = target(root, contract, rec, candidate)

    if kind == "jsonl":
        seen = set()
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        seen.add(json.loads(line)["entry_id"])
        if rec["entry_id"] in seen:
            raise Refused(f"assistance log already holds entry {rec['entry_id']!r}. The log is append-only")
        _mkdir(os.path.dirname(path))
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
        return path

    if kind.startswith("list:"):
        key = kind.split(":", 1)[1]
        items = _read(path) if os.path.exists(path) else []
        old = [i for i in items if i.get(key) == rec[key]]
        if old and old[0] == rec:
            return path
        if old and not replace:
            raise Refused(f"{key} {rec[key]!r} already exists with different content. Use --replace (old copy is kept)")
        _keep_history(path)
        items = [i for i in items if i.get(key) != rec[key]] + [rec]
        items.sort(key=lambda i: i[key])
        _atomic_write(path, _dump(items))
        return path

    if os.path.exists(path):
        old = _read(path)
        if contract == "candidate-profile":
            if rec["profile_version"] != old["profile_version"] + 1:
                raise Refused(f"profile_version must be {old['profile_version'] + 1} "
                              f"(stored version is {old['profile_version']})")
        elif old == rec:
            return path
        elif not replace:
            raise Refused(f"{path} already exists. Use --replace (old copy is kept)")
    elif contract == "candidate-profile" and rec["profile_version"] != 1:
        raise Refused("a new profile must start at profile_version 1")
    _keep_history(path)
    _atomic_write(path, _dump(rec))
    return path


def init(root):
    real = check_root(root)
    _ACTIVE_ROOT[:] = [real]
    _mkdir(real)
    _no_symlinks(real)
    os.chmod(real, 0o700)
    for d in TOP_DIRS:
        _mkdir(os.path.join(real, d))
    marker = os.path.join(real, MARKER)
    if not os.path.exists(marker):
        _atomic_write(marker, _dump({"sfi_data_folder": True, "layout_version": "1.0",
                                     "created_on": dt.date.today().isoformat()}))
    return real


def export(root, cid, out, force=False):
    _require_init(root)
    out_real = os.path.realpath(out)
    if out_real.startswith(SKILL_FOLDER + os.sep):
        raise Refused("export file may not be written inside the skill folder")
    for a in _ancestors(os.path.dirname(out_real)):
        if os.path.exists(os.path.join(a, "SKILL.md")):
            raise Refused(f"export file may not be written inside a skill folder ({a} holds SKILL.md)")
        if os.path.exists(os.path.join(a, ".git")):
            raise Refused(f"export file may not be written inside a git repository ({a} holds .git)")
    if os.path.lexists(out) and not force:
        raise Refused(f"{out} already exists. Choose a new file name, or pass --force to replace it")
    base = _cand_dir(root, cid)
    if not os.path.isdir(base):
        raise Refused(f"no data for candidate {cid!r}")
    files = {}
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for n in sorted(filenames):
            p = os.path.join(dirpath, n)
            with open(p, encoding="utf-8") as f:
                files[os.path.relpath(p, base)] = f.read()
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(out_real), prefix=".tmp-export-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(_dump({"candidate_id": cid, "exported_on": dt.date.today().isoformat(), "files": files}))
        os.replace(tmp, out_real)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return out_real, len(files)


IMPORT_MAX_BYTES = 20 * 1024 * 1024
IMPORT_MAX_FILES = 2000
_IMPORT_PATHS = [  # (regex on the path inside the candidate folder, contract, shape)
    (re.compile(r"profile\.json"), "candidate-profile", "one"),
    (re.compile(r"evidence-ledger\.json"), "evidence-entry", "list"),
    (re.compile(r"assistance-log\.jsonl"), "assistance-log-entry", "jsonl"),
    (re.compile(r"applications/[^/]+/[^/]+/eligibility\.json"), "eligibility", "one"),
    (re.compile(r"applications/[^/]+/[^/]+/fit\.json"), "fit-result", "one"),
    (re.compile(r"applications/[^/]+/[^/]+/tracker\.json"), "tracker-entry", "one"),
    (re.compile(r"artifacts/[^/]+/gate-report\.json"), "gate-report", "one"),
    (re.compile(r"artifacts/[^/]+/findings/[^/]+\.json"), "review-finding", "one"),
]


def import_candidate(root, src, replace=False):
    """Restore one candidate from a file made by export. Returns (candidate folder, files written, files skipped)."""
    _require_init(root)
    if os.path.getsize(src) > IMPORT_MAX_BYTES:
        raise Refused("the import file is larger than 20 MB")
    with open(src, encoding="utf-8") as f:
        data = V.load_json(f)
    if not isinstance(data, dict) or set(data) != {"candidate_id", "exported_on", "files"} \
            or not isinstance(data["files"], dict):
        raise Refused("this is not an SFI export file (expected candidate_id, exported_on and files)")
    cid = _safe(data["candidate_id"], "candidate id")
    files = data["files"]
    if len(files) > IMPORT_MAX_FILES:
        raise Refused(f"the export holds more than {IMPORT_MAX_FILES} files")
    plan, skipped, errors = {}, 0, []
    for rel, text in files.items():
        parts = rel.split("/") if isinstance(rel, str) else [""]
        if not isinstance(text, str) or "\\" in rel or rel.startswith("/") or not all(parts) \
                or any(x in (".", "..") for x in parts):
            raise Refused(f"unsafe file path in the export: {rel!r}")
        if ".history" in parts:
            skipped += 1
            continue
        hit = next(((c, k) for rx, c, k in _IMPORT_PATHS if rx.fullmatch(rel)), None)
        if not hit:
            raise Refused(f"the export holds a file SFI does not import: {rel!r}")
        contract, shape = hit
        try:
            if shape == "jsonl":
                recs = [V.load_json(io.StringIO(line)) for line in text.splitlines() if line.strip()]
            else:
                one = V.load_json(io.StringIO(text))
                recs = one if shape == "list" else [one]
        except ValueError as exc:
            raise Refused(f"{rel}: not valid JSON ({exc})")
        if not isinstance(recs, list) or (shape == "list" and not recs) or not all(isinstance(r, dict) for r in recs):
            raise Refused(f"{rel}: the content is not the expected kind of record")
        seen = set()
        for r in recs:
            bad = V.validate(r, contract)
            if bad:
                errors.append(f"{rel}: " + "; ".join(bad[:3]))
                continue
            if "candidate_id" in r and r["candidate_id"] != cid:
                errors.append(f"{rel}: record belongs to {r['candidate_id']!r}, not {cid!r}")
                continue
            if contract == "candidate-profile" and not r["consent"]["data_storage"]:
                errors.append(f"{rel}: the profile does not record the candidate's consent to storage")
                continue
            try:
                path, _ = target(root, contract, r, cid)
            except Refused as exc:
                errors.append(f"{rel}: {exc}")
                continue
            want = os.path.relpath(path, _cand_dir(root, cid)).replace(os.sep, "/")
            if want != rel:
                errors.append(f"{rel}: the record belongs at {want}")
            if shape in ("list", "jsonl"):
                key = r.get("evidence_id") if shape == "list" else r.get("entry_id")
                if key in seen:
                    errors.append(f"{rel}: repeated id {key!r}")
                seen.add(key)
        plan[rel] = text
    if errors:
        raise Refused("import refused, nothing written: " + " | ".join(errors[:5])
                      + (f" (and {len(errors) - 5} more)" if len(errors) > 5 else ""))
    if "profile.json" not in plan:
        raise Refused("the export holds no profile.json")
    dest = _cand_dir(root, cid)
    if os.path.lexists(dest) and not replace:
        raise Refused(f"candidate {cid!r} already has data here. Use --replace (the old folder is kept in .import-backup/)")
    stage = tempfile.mkdtemp(dir=root, prefix=".import-tmp-")
    backup = None
    try:
        os.chmod(stage, 0o700)
        _inside_root(stage)
        for rel, text in plan.items():
            _atomic_write(os.path.join(stage, cid, *rel.split("/")), text)
        if os.path.lexists(dest):
            _mkdir(os.path.join(root, ".import-backup"))
            stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = os.path.join(root, ".import-backup", f"{cid}.{stamp}")
            os.rename(dest, backup)
        os.rename(os.path.join(stage, cid), dest)
    except BaseException:
        if backup and os.path.lexists(backup) and not os.path.lexists(dest):
            os.rename(backup, dest)
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    _no_symlinks(root)
    return dest, len(plan), skipped


def delete(root, cid, confirm):
    _require_init(root)
    if confirm != cid:
        raise Refused("--confirm must repeat the candidate id exactly")
    base = _cand_dir(root, cid)
    if not os.path.isdir(base):
        raise Refused(f"no data for candidate {cid!r}")
    shutil.rmtree(base)
    return base


def _parents(path):  # RV11-08: the folders above a path, nearest first (the path itself is not included)
    out, q = [], os.path.dirname(path)
    while q and q != os.path.dirname(q):
        out.append(q)
        q = os.path.dirname(q)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["init", "check", "put", "get", "list", "export", "import", "delete"])
    ap.add_argument("--root", default=default_root())
    ap.add_argument("--candidate-consent", action="store_true")
    ap.add_argument("--contract")
    ap.add_argument("--file")
    ap.add_argument("--candidate")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--key")
    ap.add_argument("--out")
    ap.add_argument("--confirm")
    ap.add_argument("--force", action="store_true", help="export: replace an existing file")
    a = ap.parse_args(argv)
    try:
        if a.command == "check":
            real = check_root(a.root)
            if os.path.isdir(real):
                print(f"OK: {real} may hold SFI data")
            elif os.path.lexists(real):  # RV10-10: a file (or link) is in the way, so init would fail
                raise Refused(f"{real} exists but is not a folder. Choose another path")
            elif any(os.path.lexists(q) and not os.path.isdir(q) for q in _parents(real)):  # RV11-08
                raise Refused(f"a part of {real} is a file, not a folder. Choose another path")
            else:  # M09 (SK-11): say so, so the next step (consent, then init) is clear
                print(f"OK: {real} may hold SFI data. The folder does not exist yet: ask for consent, then run init")
            return 0
        root = check_root(a.root)
        if a.command == "init":
            if not a.candidate_consent:
                print("refused: init needs --candidate-consent. Ask the candidate first.", file=sys.stderr)
                return 1
            print(f"OK: data folder ready at {init(root)}")
            return 0
        if a.command == "put":
            if not a.contract or not a.file:
                print("error: put needs --contract and --file", file=sys.stderr)
                return 2
            with open(a.file, encoding="utf-8") as f:
                rec = V.load_json(f)
            print(f"OK: stored {a.contract} at {put(root, a.contract, rec, a.candidate, a.replace)}")
            return 0
        if a.command == "get":
            return _get(root, a)
        if a.command == "list":
            _require_init(root)
            base = _cand_dir(root, a.candidate) if a.candidate else root
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = sorted(d for d in dirnames if d not in (".history", ".import-backup"))
                for n in sorted(filenames):
                    if not n.startswith("."):
                        print(os.path.relpath(os.path.join(dirpath, n), root))
            return 0
        if a.command == "export":
            if not a.candidate or not a.out:
                print("error: export needs --candidate and --out", file=sys.stderr)
                return 2
            path, n = export(root, a.candidate, a.out, a.force)
            print(f"OK: exported {n} files to {path}. This copy is not removed by delete: remove it yourself when done")
            return 0
        if a.command == "import":
            if not a.file:
                print("error: import needs --file", file=sys.stderr)
                return 2
            if not a.candidate_consent:
                print("refused: import needs --candidate-consent. Ask the candidate first, naming the file.", file=sys.stderr)
                return 1
            dest, n, sk = import_candidate(root, a.file, a.replace)
            print(f"OK: imported {n} files to {dest}" + (f" ({sk} history copies skipped)" if sk else ""))
            return 0
        if a.command == "delete":
            if not a.candidate:
                print("error: delete needs --candidate", file=sys.stderr)
                return 2
            print(f"OK: deleted {delete(root, a.candidate, a.confirm)}")
            return 0
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 2


def _get(root, a):
    _require_init(root)
    if not a.contract or not a.key:
        print("error: get needs --contract and --key", file=sys.stderr)
        return 2
    k = a.key
    if a.contract in ("opportunity", "ai-use-policy", "eligibility", "fit-result", "tracker-entry"):
        if k.count("/") != 1:
            raise Refused("key must be <opportunity_id>/<cycle>")
        opp, cyc = k.split("/")
        rec = {"opportunity_id": opp, "cycle": cyc, "candidate_id": a.candidate or ""}
        if a.contract in ("eligibility", "fit-result", "tracker-entry") and not a.candidate:
            raise Refused(f"{a.contract} needs --candidate")
        path, _ = target(root, a.contract, rec)
    elif a.contract == "candidate-profile":
        path, _ = target(root, a.contract, {"candidate_id": k})
    elif a.contract in ("evidence-entry", "assistance-log-entry"):
        if not a.candidate:
            raise Refused(f"{a.contract} needs --candidate")
        path, _ = target(root, a.contract, {"candidate_id": a.candidate})
    elif a.contract == "rubric":
        path, _ = target(root, a.contract, {"rubric_id": k})
    elif a.contract == "gate-report":
        path, _ = target(root, a.contract, {"artifact_id": k}, a.candidate)
    elif a.contract == "source-entry":
        path, _ = target(root, a.contract, {})
    else:
        raise Refused(f"get does not support {a.contract!r}")
    if not os.path.exists(path):
        print(f"not found: {os.path.relpath(path, root)}", file=sys.stderr)
        return 1
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if a.contract in ("evidence-entry", "source-entry") and k not in ("evidence", "sources", "all"):
        idk = "evidence_id" if a.contract == "evidence-entry" else "source_id"
        hits = [i for i in json.loads(text) if i.get(idk) == k]
        if not hits:
            print(f"not found: {k}", file=sys.stderr)
            return 1
        text = _dump(hits[0])
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
