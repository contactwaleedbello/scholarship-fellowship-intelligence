"""M06 portfolio fixes from the re-review of M05 (RR6-17, RR6-18). All data is synthetic."""
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_m05_portfolio import PortfolioBase, opp, track, P, TODAY, CAND  # noqa: E402,F401


class DeadlineTodayInUtc(PortfolioBase):  # RR6-17
    def test_tomorrow_in_own_zone_but_today_in_utc_is_flagged(self):
        # 05:00 on 12 Dec in Kiritimati (UTC+14) is 15:00 UTC on 11 Dec
        self.add(opp("synth-a", "2026-12-12", time="05:00", timezone="Pacific/Kiritimati"), track("synth-a"))
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "DEADLINE_TODAY")), 1)
        res = P.portfolio(self.root, CAND, TODAY, "2026-12-11T16:00Z")
        self.assertEqual(len(self.flags(res, "DEADLINE_PASSED")), 1)

    def test_tomorrow_in_utc_is_not_flagged(self):
        self.add(opp("synth-a", "2026-12-12", time="17:00", timezone="Europe/London"), track("synth-a"))
        self.assertEqual(self.flags(self.run_p(), "DEADLINE_TODAY"), [])


class DuplicateTracker(PortfolioBase):  # RR6-18
    def test_copied_ids_give_one_row_and_a_flag(self):
        self.add(opp("synth-a", "2027-01-20"), track("synth-a"))
        self.add(opp("synth-b", "2027-01-21"), track("synth-b"))
        path = os.path.join(self.root, "candidates", CAND, "applications", "synth-b", "2027", "tracker.json")
        self.assertTrue(os.path.isfile(path), path)
        with open(path, "w") as f:
            json.dump(track("synth-a"), f)
        res = self.run_p()
        self.assertEqual([r["key"] for r in res["applications"]], ["synth-a/2027"])
        self.assertEqual(len(self.flags(res, "DUPLICATE_TRACKER")), 1)
        self.assertFalse([f for f in self.flags(res, "CLASH") if f["applications"][0] == f["applications"][1]])


    def test_tracker_in_its_own_folder_wins(self):  # ADV-M06-16
        self.add(opp("synth-a", "2027-01-20"), track("synth-a"))
        self.add(opp("synth-b", "2027-01-21"), track("synth-b", next_action_date="2026-12-05"))
        stale = os.path.join(self.root, "candidates", CAND, "applications", "synth-a", "2026")
        os.makedirs(stale)
        with open(os.path.join(stale, "tracker.json"), "w") as f:  # an old misplaced copy, sorted first
            json.dump(track("synth-b", status="WITHDRAWN"), f)
        res = self.run_p()
        b = next(r for r in res["applications"] if r["key"] == "synth-b/2027")
        self.assertEqual(b["status"], "PREPARING")
        dup = self.flags(res, "DUPLICATE_TRACKER")
        self.assertEqual(len(dup), 1)
        self.assertIn("synth-a/2026/tracker.json", dup[0]["detail"])
        self.assertIn("WITHDRAWN", dup[0]["detail"])

if __name__ == "__main__":
    unittest.main()
