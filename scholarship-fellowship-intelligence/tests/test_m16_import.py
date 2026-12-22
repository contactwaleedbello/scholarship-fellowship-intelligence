"""Tests for sfi_store import (CC-245). Synthetic data only.  Run from the skill folder:
python3 -I -m unittest discover -s tests -v"""
import contextlib
import copy
import io
import json
import os
import stat
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests", "fixtures"))

import sfi_store as S  # noqa: E402
import make_fixtures as F  # noqa: E402

CID = "synth-cand-01"


def profile():
    p = copy.deepcopy(F.PROFILE)
    p["profile_version"] = 1
    p.pop("history", None)
    return p


def tree(root):
    """Every file under the candidate folder (history copies left out), as {relative path: text}."""
    base = os.path.join(root, "candidates", CID)
    out = {}
    for d, ds, fs in os.walk(base):
        ds[:] = [x for x in ds if x != ".history"]
        for n in fs:
            p = os.path.join(d, n)
            out[os.path.relpath(p, base)] = open(p, encoding="utf-8").read()
    return out


class ImportBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, "src-data")
        self.dst = os.path.join(self.tmp, "dst-data")
        S.init(self.src)
        S.init(self.dst)
        S.put(self.src, "candidate-profile", profile())
        for e in F.EVIDENCE[:2]:
            S.put(self.src, "evidence-entry", e)
        S.put(self.src, "assistance-log-entry", F.ASSIST_LOG[0])
        S.put(self.src, "eligibility", F.ELIGIBILITY)
        S.put(self.src, "fit-result", F.FIT)
        S.put(self.src, "review-finding", copy.deepcopy(F.FINDINGS[0]), candidate=CID)
        self.exp = os.path.join(self.tmp, "export.json")
        S.export(self.src, CID, self.exp)

    def edited(self, fn):
        d = json.load(open(self.exp, encoding="utf-8"))
        fn(d)
        p = os.path.join(self.tmp, "edited.json")
        json.dump(d, open(p, "w", encoding="utf-8"))
        return p

    def assert_nothing_written(self):
        self.assertFalse(os.path.exists(os.path.join(self.dst, "candidates", CID)))
        self.assertEqual([n for n in os.listdir(self.dst) if n.startswith(".import-tmp")], [])


class RoundTrip(ImportBase):
    def test_export_then_import_restores_every_file(self):
        dest, n, skipped = S.import_candidate(self.dst, self.exp)
        self.assertEqual(tree(self.dst), tree(self.src))
        self.assertEqual(n, len(tree(self.src)))
        self.assertGreaterEqual(n, 6)
        history = [k for k in json.load(open(self.exp, encoding="utf-8"))["files"] if ".history" in k.split("/")]
        self.assertEqual(skipped, len(history))   # history copies are skipped, not restored

    def test_imported_files_are_private(self):
        S.import_candidate(self.dst, self.exp)
        base = os.path.join(self.dst, "candidates", CID)
        for d, ds, fs in os.walk(base):
            self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700, d)
            for n in fs:
                self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode), 0o600, n)

    def test_imported_data_is_usable(self):
        S.import_candidate(self.dst, self.exp)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = S.main(["get", "--root", self.dst, "--contract", "candidate-profile", "--key", CID])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue())["candidate_id"], CID)
        # the log is still append-only after an import
        with self.assertRaises(S.Refused):
            S.put(self.dst, "assistance-log-entry", F.ASSIST_LOG[0])

    def test_delete_then_import_restores(self):
        S.delete(self.src, CID, CID)
        S.import_candidate(self.src, self.exp)
        self.assertGreaterEqual(len(tree(self.src)), 6)

    def test_cli_needs_consent_then_works(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = S.main(["import", "--root", self.dst, "--file", self.exp])
        self.assertEqual(rc, 1)
        self.assertIn("--candidate-consent", err.getvalue())
        self.assert_nothing_written()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = S.main(["import", "--root", self.dst, "--file", self.exp, "--candidate-consent"])
        self.assertEqual(rc, 0)
        self.assertIn("imported", out.getvalue())

    def test_list_hides_backups(self):
        S.import_candidate(self.dst, self.exp)
        S.import_candidate(self.dst, self.exp, replace=True)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            S.main(["list", "--root", self.dst])
        self.assertNotIn(".import-backup", out.getvalue())


class Permissions(unittest.TestCase):
    def test_put_creates_every_folder_as_0700(self):
        tmp = tempfile.mkdtemp()
        root = os.path.join(tmp, "d")
        S.init(root)
        S.put(root, "candidate-profile", profile())
        S.put(root, "eligibility", F.ELIGIBILITY)
        for d, ds, fs in os.walk(root):
            self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700, d)


class Replace(ImportBase):
    def test_existing_candidate_refused_without_replace(self):
        S.import_candidate(self.dst, self.exp)
        before = tree(self.dst)
        with self.assertRaises(S.Refused):
            S.import_candidate(self.dst, self.exp)
        self.assertEqual(tree(self.dst), before)

    def test_replace_keeps_old_copy(self):
        S.put(self.dst, "candidate-profile", profile())
        old = tree(self.dst)
        S.import_candidate(self.dst, self.exp, replace=True)
        self.assertEqual(tree(self.dst), tree(self.src))
        backups = os.listdir(os.path.join(self.dst, ".import-backup"))
        self.assertEqual(len(backups), 1)
        kept = os.path.join(self.dst, ".import-backup", backups[0], "profile.json")
        self.assertEqual(open(kept, encoding="utf-8").read(), old["profile.json"])

    def test_failed_replace_leaves_old_data(self):
        S.put(self.dst, "candidate-profile", profile())
        before = tree(self.dst)
        bad = self.edited(lambda d: d["files"].__setitem__("notes.txt", "x"))
        with self.assertRaises(S.Refused):
            S.import_candidate(self.dst, bad, replace=True)
        self.assertEqual(tree(self.dst), before)


class Refusals(ImportBase):
    def refuses(self, fn):
        p = self.edited(fn)
        with self.assertRaises(S.Refused):
            S.import_candidate(self.dst, p)
        self.assert_nothing_written()

    def test_one_invalid_record_refuses_everything(self):
        def f(d):
            r = json.loads(d["files"]["profile.json"])
            del r["consent"]
            d["files"]["profile.json"] = json.dumps(r)
        self.refuses(f)

    def test_profile_without_storage_consent(self):
        def f(d):
            r = json.loads(d["files"]["profile.json"])
            r["consent"]["data_storage"] = False
            d["files"]["profile.json"] = json.dumps(r)
        self.refuses(f)

    def test_record_for_another_candidate(self):
        def f(d):
            r = json.loads(d["files"]["profile.json"])
            r["candidate_id"] = "synth-other"
            d["files"]["profile.json"] = json.dumps(r)
        self.refuses(f)

    def test_record_at_the_wrong_path(self):
        def f(d):
            k = next(k for k in d["files"] if k.endswith("eligibility.json"))
            d["files"]["applications/other-prog/2099/eligibility.json"] = d["files"].pop(k)
        self.refuses(f)

    def test_unsafe_paths(self):
        for bad in ("../escape.json", "/etc/passwd", "a\\b.json", "applications//x.json", "./profile.json", ""):
            self.refuses(lambda d, b=bad: d["files"].__setitem__(b, "{}"))

    def test_unknown_file_kind(self):
        self.refuses(lambda d: d["files"].__setitem__("notes.txt", "hello"))
        self.refuses(lambda d: d["files"].__setitem__("run.sh", "rm -rf /"))

    def test_no_profile(self):
        self.refuses(lambda d: d["files"].pop("profile.json"))

    def test_candidate_id_cannot_be_a_path(self):
        self.refuses(lambda d: d.__setitem__("candidate_id", "../../x"))

    def test_not_an_export_file(self):
        for payload in ('{"hello": 1}', "[]", "not json", '{"candidate_id": "synth-a", "exported_on": "x", "files": [], "x": 1}',
                        '{"candidate_id": "synth-a", "exported_on": "x", "files": {"profile.json": NaN}}'):
            p = os.path.join(self.tmp, "x.json")
            open(p, "w").write(payload)
            with self.assertRaises((S.Refused, ValueError)):
                S.import_candidate(self.dst, p)
        self.assert_nothing_written()

    def test_file_too_large(self):
        p = os.path.join(self.tmp, "big.json")
        with open(p, "w") as f:
            f.write(" " * (S.IMPORT_MAX_BYTES + 1))
        with self.assertRaises(S.Refused):
            S.import_candidate(self.dst, p)

    def test_needs_initialised_folder(self):
        fresh = os.path.join(self.tmp, "never-initialised")
        with self.assertRaises(S.Refused):
            S.import_candidate(fresh, self.exp)

    def test_repeated_ledger_id(self):
        def f(d):
            led = json.loads(d["files"]["evidence-ledger.json"])
            led.append(copy.deepcopy(led[0]))
            d["files"]["evidence-ledger.json"] = json.dumps(led)
        self.refuses(f)

    def test_history_copies_are_skipped_not_trusted(self):
        p = self.edited(lambda d: d["files"].__setitem__(".history/profile.json.20260101", "{ not even json"))
        dest, n, skipped = S.import_candidate(self.dst, p)
        self.assertEqual(skipped, 2)   # the one added here and the one the source already held
        self.assertEqual(tree(self.dst), tree(self.src))

    def test_cannot_write_through_a_symlink(self):
        outside = tempfile.mkdtemp()
        os.symlink(outside, os.path.join(self.dst, "candidates", CID))
        with self.assertRaises(S.Refused):
            S.import_candidate(self.dst, self.exp, replace=True)
        self.assertEqual(os.listdir(outside), [])


if __name__ == "__main__":
    unittest.main()
