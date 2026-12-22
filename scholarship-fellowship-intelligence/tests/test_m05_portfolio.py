"""M05 tests for sfi_portfolio.py (modes 16 and 17). All data is synthetic."""
import contextlib
import copy
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, os.path.join(HERE, "fixtures"))
import sfi_portfolio as P  # noqa: E402
import sfi_store as S  # noqa: E402
import make_fixtures as F  # noqa: E402

TODAY = "2026-12-11"
CAND = "synth-cand-01"


def opp(oid, date, checked="2026-12-05", **dl):
    o = copy.deepcopy(F.OPPORTUNITY)
    o.update(opportunity_id=oid, checked_on=checked, name=f"Synthetic {oid}")
    o["deadline"] = dict({"date": date, "time": "17:00", "timezone": "Europe/London"}, **dl)
    return o


def track(oid, status="PREPARING", **kw):
    t = {"schema_version": "1.0", "candidate_id": CAND, "opportunity_id": oid, "cycle": "2027", "status": status,
         "updated_on": TODAY, "status_set_by": "SFI", "next_action": "ask referee", "next_action_date": "2026-12-20"}
    t.update(kw)
    return t


class PortfolioBase(unittest.TestCase):
    def setUp(self):
        self.root = os.path.join(tempfile.mkdtemp(), "sfi-data")
        S.init(self.root)
        S.put(self.root, "candidate-profile", dict(copy.deepcopy(F.BUNDLE_OK["profile"]), profile_version=1))

    def add(self, o, t):
        S.put(self.root, "opportunity", o)
        S.put(self.root, "tracker-entry", t)

    def run_p(self):
        return P.portfolio(self.root, CAND, TODAY)

    def flags(self, res, name):
        return [f for f in res["flags"] if f["flag"] == name]



class Portfolio(PortfolioBase):
    def test_sorted_by_deadline_with_days_left(self):
        self.add(opp("synth-b", "2027-03-01"), track("synth-b"))
        self.add(opp("synth-a", "2027-01-20"), track("synth-a"))
        res = self.run_p()
        self.assertEqual([r["opportunity_id"] for r in res["applications"]], ["synth-a", "synth-b"])
        self.assertEqual(res["applications"][0]["days_left"], 40)

    def test_clash_within_seven_days(self):
        self.add(opp("synth-a", "2027-02-01"), track("synth-a"))
        self.add(opp("synth-b", "2027-02-06"), track("synth-b"))
        self.add(opp("synth-c", "2027-04-01"), track("synth-c"))
        clashes = self.flags(self.run_p(), "CLASH")
        self.assertEqual(len(clashes), 1)
        self.assertEqual(sorted(clashes[0]["applications"]), ["synth-a/2027", "synth-b/2027"])

    def test_inactive_applications_do_not_clash(self):
        self.add(opp("synth-a", "2027-02-01"), track("synth-a"))
        self.add(opp("synth-b", "2027-02-03"), track("synth-b", status="WITHDRAWN", status_set_by="CANDIDATE"))
        self.assertEqual(self.flags(self.run_p(), "CLASH"), [])

    def test_deadline_passed_overdue_and_no_next_action(self):
        self.add(opp("synth-a", "2026-12-01"), track("synth-a", next_action_date="2026-12-05"))
        t = track("synth-b")
        del t["next_action"], t["next_action_date"]
        self.add(opp("synth-b", "2027-05-01"), t)
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "DEADLINE_PASSED")), 1)
        self.assertEqual(len(self.flags(res, "OVERDUE_ACTION")), 1)
        self.assertEqual(self.flags(res, "NO_NEXT_ACTION")[0]["applications"], ["synth-b/2027"])

    def test_referee_load_and_late_referee(self):
        for i, d in enumerate(("2027-01-10", "2027-03-01", "2027-05-01")):
            refs = [{"referee_label": "Referee A", "status": "ASKED"}]
            if i == 0:
                refs[0]["due"] = "2027-01-15"
            self.add(opp(f"synth-{i}", d), track(f"synth-{i}", referees=refs))
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "REFEREE_LOAD")[0]["applications"]), 3)
        self.assertEqual(self.flags(res, "REFEREE_LATE")[0]["applications"], ["synth-0/2027"])

    def test_stale_check_and_missing_opportunity(self):
        self.add(opp("synth-a", "2027-05-01", checked="2026-10-01"), track("synth-a"))
        S.put(self.root, "tracker-entry", track("synth-z"))
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "STALE_CHECK")), 1)
        self.assertEqual(self.flags(res, "NO_OPPORTUNITY")[0]["applications"], ["synth-z/2027"])

    def test_ambiguous_time_zone_uses_earliest_moment(self):
        o = opp("synth-a", "2027-05-01")
        del o["deadline"]["timezone"]
        o["deadline"]["timezone_ambiguous"] = True
        self.add(o, track("synth-a"))
        row = self.run_p()["applications"][0]
        self.assertIn("time zone not confirmed", row["deadline_note"])

    def test_ambiguous_zone_shows_the_programmes_own_words(self):  # SK-18, CC-193/194
        o = opp("synth-a", "2027-05-01")
        del o["deadline"]["timezone"]
        o["deadline"]["timezone_ambiguous"] = True
        o["deadline"]["timezone_as_published"] = "Brindle time"
        self.add(o, track("synth-a"))
        row = self.run_p()["applications"][0]
        self.assertIn('(the programme wrote "Brindle time")', row["deadline_note"])

    def test_refuses_an_uninitialised_or_unsafe_folder(self):
        with self.assertRaises(S.Refused):
            P.portfolio(os.path.join(tempfile.mkdtemp(), "nothing"), CAND, TODAY)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(P.main(["portfolio", "--root", os.path.join(HERE, ".."), "--candidate", CAND,
                                     "--today", TODAY]), 1)


class PortfolioM05(PortfolioBase):  # ADV-M05-20, -21, -23
    def test_20_deadline_today_flag_and_now(self):
        self.add(opp("synth-a", TODAY, time="09:00"), track("synth-a"))
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "DEADLINE_TODAY")), 1)
        self.assertIn("2026-12-11T09:00Z", self.flags(res, "DEADLINE_TODAY")[0]["detail"])
        res = P.portfolio(self.root, CAND, TODAY, now=TODAY + "T10:00Z")
        self.assertEqual(len(self.flags(res, "DEADLINE_PASSED")), 1)
        self.assertEqual(self.flags(res, "DEADLINE_TODAY"), [])
        with self.assertRaises(ValueError):
            P.portfolio(self.root, CAND, TODAY, now="2026-12-12T10:00Z")

    def test_21_only_plain_dates(self):
        for bad in ("20261211", "2026-W50-5", "2026-12-11T00:00"):
            with self.assertRaises(ValueError, msg=bad):
                P.portfolio(self.root, CAND, bad)

    def test_23_stray_file_misplaced_tracker_and_passed_clash(self):
        self.add(opp("synth-a", "2027-02-01"), track("synth-a"))
        apps = os.path.join(S._cand_dir(self.root, CAND), "applications")
        with open(os.path.join(apps, ".DS_Store"), "w") as f:
            f.write("x")
        self.assertEqual(len(self.run_p()["applications"]), 1)
        # a tracker for synth-b saved in synth-c's folder: its own (passed) deadline is used and flagged
        self.add(opp("synth-c", "2027-02-02"), track("synth-c"))
        S.put(self.root, "opportunity", opp("synth-b", "2026-12-01"))
        cdir = os.path.join(apps, "synth-c", "2027")
        with open(os.path.join(cdir, "tracker.json"), "w") as f:
            json.dump(track("synth-b"), f)
        res = self.run_p()
        self.assertEqual(len(self.flags(res, "TRACKER_MISPLACED")), 1)
        self.assertEqual(len(self.flags(res, "DEADLINE_PASSED")), 1)
        self.assertEqual(self.flags(res, "CLASH"), [])  # the passed one does not clash


class OffersM05(unittest.TestCase):  # ADV-M05-22
    def test_22_two_decimals_passed_accept_by_and_rescaled_weights(self):
        d = {"criteria": {"a": 0.3333, "b": 0.3333, "c": 0.3334 - 0.0009},
             "offers": [{"offer_id": "o1", "name": "A", "source": "x", "accept_by": "2027-04-01",
                         "scores": {"a": 100, "b": 100, "c": 100}},
                        {"offer_id": "o2", "name": "B", "source": "y", "scores": {"a": 100, "b": 100, "c": 99.9}}]}
        res = P.offers(d, "2027-04-10")
        self.assertEqual(res["offers"][0]["weighted_total"], 100.0)
        self.assertEqual(res["offers"][0]["flag"], "ACCEPT_BY_PASSED")
        self.assertIn("weights_note", res)
        self.assertIn("close_note", res)
        self.assertNotEqual(res["offers"][0]["weighted_total"], res["offers"][1]["weighted_total"])


class Offers(unittest.TestCase):
    def data(self, **kw):
        d = {"criteria": {"funding": 0.5, "research fit": 0.3, "location": 0.2},
             "offers": [{"offer_id": "o1", "name": "Synthetic A", "source": "offer letter 2027-04-02",
                         "accept_by": "2027-04-30", "scores": {"funding": 80, "research fit": 60, "location": 50}},
                        {"offer_id": "o2", "name": "Synthetic B", "source": "offer letter 2027-04-05",
                         "scores": {"funding": 90, "research fit": 40}}]}
        d.update(kw)
        return d

    def test_weighted_total_of_the_candidates_own_scores(self):
        res = P.offers(self.data(), "2027-04-10")
        self.assertEqual(res["offers"][0]["weighted_total"], 68.0)
        self.assertEqual(res["offers"][0]["days_to_accept"], 20)
        self.assertIn("Not a recommendation", res["label"])

    def test_missing_scores_give_no_total(self):
        o2 = P.offers(self.data(), "2027-04-10")["offers"][1]
        self.assertIsNone(o2["weighted_total"])
        self.assertEqual(o2["missing_scores"], ["location"])

    def test_bad_inputs_refused(self):
        bad = [
            self.data(criteria={"funding": 0.5, "location": 0.4}),
            self.data(criteria={"funding": 1.0, "location": 0}),
            self.data(criteria={"funding": True}),
            self.data(offers=[]),
            self.data(offers=[{"offer_id": "o1", "name": "A", "scores": {}}]),
            self.data(offers=[{"offer_id": "o1", "name": "A", "source": "x", "scores": {"funding": 101}}]),
            self.data(offers=[{"offer_id": "o1", "name": "A", "source": "x", "scores": {"salary": 50}}]),
            self.data(offers=[{"offer_id": "o1", "name": "A", "source": "x"}] * 2),
        ]
        for d in bad:
            with self.assertRaises(ValueError, msg=json.dumps(d)[:120]):
                P.offers(d, "2027-04-10")

    def test_cli_offers_exit_codes(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "offers.json")
            with open(p, "w") as f:
                json.dump(self.data(), f)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(P.main(["offers", "--file", p, "--today", "2027-04-10"]), 0)
            with open(p, "w") as f:
                json.dump({"criteria": {}}, f)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(P.main(["offers", "--file", p, "--today", "2027-04-10"]), 2)


if __name__ == "__main__":
    unittest.main()
