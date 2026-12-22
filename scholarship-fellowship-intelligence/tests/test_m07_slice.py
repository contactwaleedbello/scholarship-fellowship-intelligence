"""M07 fixes for skill problems found by slice P4 (CC-142). Synthetic data only; no network."""
import contextlib
import copy
import datetime as dt
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_dates as D  # noqa: E402
import sfi_gates as G  # noqa: E402
import sfi_monitor as M  # noqa: E402
import sfi_profile as P  # noqa: E402
from test_m05_gates import bundle  # noqa: E402
from test_m06_profile import base  # noqa: E402


class AddDays(unittest.TestCase):  # SP-05
    def test_add_days(self):
        self.assertEqual(D.add_days("2027-05-20", 7), {"date": "2027-05-20", "days": 7, "result": "2027-05-27",
                                                       "weekday": "Thursday"})
        self.assertEqual(D.add_days("2028-02-28", 1)["result"], "2028-02-29")
        with self.assertRaises(ValueError):
            D.add_days("20 May", 7)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(D.main(["add-days", "--date", "2027-05-20", "--days", "-20"]), 0)
        self.assertEqual(json.loads(out.getvalue())["result"], "2027-04-30")


class PlanDraft(unittest.TestCase):  # SP-06
    def test_plan_shows_a_draft_and_run_refuses_it(self):
        d = tempfile.mkdtemp()
        w = os.path.join(tempfile.mkdtemp(), "w.json")
        with open(w, "w") as f:
            json.dump({"pages": [{"url": "https://a.example.org/x", "label": "x"}]}, f)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(M.main(["plan", "--watchlist", w, "--state", d, "--today", "2027-05-20", "--draft"]), 0)
        res = json.loads(out.getvalue())
        self.assertIn("Not approved", res["DRAFT"])
        self.assertEqual(res["requests_at_most"], 2)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(M.main(["run", "--watchlist", w, "--state", d, "--today", "2027-05-20"]), 2)
            self.assertEqual(M.main(["plan", "--watchlist", w, "--state", d, "--today", "2027-05-20"]), 2)


class GatesSlice(unittest.TestCase):  # SP-08, SP-09
    def g(self, b, gate):
        return next(x for x in G.run(b)["gates"] if x["gate"] == gate)

    def test_offline_does_not_hide_an_old_check(self):
        b = bundle()
        b["offline"] = True
        b["opportunity"]["checked_on"] = (dt.date.fromisoformat(b["today"]) - dt.timedelta(days=32)).isoformat()
        self.assertEqual(self.g(b, "G3")["status"], "FAIL")
        b["opportunity"]["checked_on"] = b["today"]
        self.assertEqual(self.g(b, "G3")["status"], "HOLD")

    def test_not_written_yet_note_is_a_placeholder(self):
        for t in ["[I have not written this part yet.]", "[Methods to be added]", "[write this later]"]:
            self.assertTrue(G.placeholders(t), t)
        for t in ["[1]", "[see Table 2]", "the results are not yet written up in [Smith 2020]"]:
            self.assertFalse(G.placeholders(t), t)


class Readback(unittest.TestCase):  # SP-10
    def test_lists_core_facts_not_given(self):
        p = base()
        del p["fields"]["work_experience_months"]
        self.assertIn("Not given yet (left blank, never guessed): work experience months", P.readback(p))
        self.assertNotIn("Not given yet", P.readback(base()))


class StoreHelp(unittest.TestCase):  # SP-07
    def test_help_gives_the_candidate_id_form(self):
        with open(os.path.join(HERE, "..", "scripts", "sfi_store.py"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("candidate-profile       --key <candidate_id>", text)
        self.assertNotIn("get keys: profile |", text)


if __name__ == "__main__":
    unittest.main()
