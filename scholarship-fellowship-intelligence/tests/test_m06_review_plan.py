"""M06 tests for sfi_review_plan.py (decision M06-D2: every file read; linked files together)."""
import contextlib
import io
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import sfi_review_plan as R  # noqa: E402

ROLES = ["RV1", "RV2", "RV3", "RV4"]


def package(n, core=("essay.txt",)):
    files = [{"path": p, "core": True} for p in core] + [{"path": f"f{i:02d}.txt"} for i in range(n)]
    return files


class Plan(unittest.TestCase):
    def run_plan(self, **kw):
        d = {"reviewers": ROLES, "budget": 8, "files": package(20)}
        d.update(kw)
        return R.plan(d)

    def test_every_file_read_and_budget_kept(self):
        res = self.run_plan()
        self.assertEqual(res["unread"], [])
        for r, fs in res["reviewers"].items():
            self.assertLessEqual(len(fs), 8, r)
            self.assertEqual(len(fs), len(set(fs)), r)
        self.assertEqual(set(res["readers"]), {f["path"] for f in package(20)})

    def test_core_files_go_to_every_reviewer(self):
        res = self.run_plan()
        for fs in res["reviewers"].values():
            self.assertIn("essay.txt", fs)
        self.assertEqual(res["readers"]["essay.txt"], ROLES)

    def test_each_group_is_held_whole_and_shared_files_do_not_merge_groups(self):  # CC-122
        groups = [["f00.txt", "f01.txt"], ["f01.txt", "f02.txt"], ["f10.txt", "f11.txt"]]
        res = self.run_plan(groups=groups)
        self.assertTrue(res["groups_kept_together"])
        every = list(res["reviewers"].values())
        for g in groups:
            self.assertTrue(any(set(g) <= set(fs) for fs in every), g)

    def test_hub_file_shared_by_many_groups_still_plans(self):  # CC-122: F6 refused with merged groups
        files = [{"path": "essay.txt", "core": True}] + [{"path": f"a{i}.txt"} for i in range(6)] + \
            [{"path": "ledger.json"}, {"path": "cv.txt"}]
        groups = [[f"a{i}.txt", "ledger.json", "cv.txt"] for i in range(6)]
        res = R.plan({"reviewers": ROLES, "budget": 8, "files": files, "groups": groups})
        self.assertTrue(res["groups_kept_together"])
        self.assertEqual(res["unread"], [])
        self.assertTrue(all(len(fs) <= 8 for fs in res["reviewers"].values()))

    def test_spare_room_gives_second_readers(self):
        res = self.run_plan(files=package(8))
        self.assertTrue(all(len(v) >= 2 for v in res["readers"].values()))
        self.assertEqual(res["single_reader"], [])

    def test_too_little_budget_is_refused_with_the_budget_needed(self):
        with self.assertRaises(R.PlanError) as cm:
            self.run_plan(files=package(35))  # 36 files, 4 reviewers at 8: cannot cover
        self.assertEqual(cm.exception.code, 3)
        self.assertIn("A budget of 10 works", cm.exception.message)
        self.assertEqual(R.plan({"reviewers": ROLES, "budget": 10, "files": package(35)})["unread"], [])

    def test_group_bigger_than_budget_is_refused(self):
        g = [[f"f{i:02d}.txt" for i in range(8)]]
        with self.assertRaises(R.PlanError) as cm:
            self.run_plan(groups=g)
        self.assertIn("Raise the budget to 9", cm.exception.message)

    def test_second_pass_takes_least_read_files_whole_groups(self):
        res = self.run_plan(files=package(28), groups=[["f00.txt", "f01.txt"]],
                            second_pass={"reviewer": "RV4b", "budget": 4})
        extra = res["second_pass"]["RV4b"]
        self.assertLessEqual(len(extra), 4)
        self.assertTrue(extra)
        for p in extra:  # RV4b only takes files that had a single reader before it
            self.assertEqual(len(res["readers"][p]), 2, p)
        if "f00.txt" in extra:
            self.assertIn("f01.txt", extra)
        for p in extra:
            self.assertIn("RV4b", res["readers"][p])

    def test_same_input_same_plan(self):
        self.assertEqual(self.run_plan(groups=[["f03.txt", "f07.txt"]]), self.run_plan(groups=[["f03.txt", "f07.txt"]]))

    def test_bad_inputs_refused(self):
        bad = [
            {"reviewers": [], "budget": 8, "files": package(3)},
            {"reviewers": ["RV1", "RV1"], "budget": 8, "files": package(3)},
            {"reviewers": ROLES, "budget": 0, "files": package(3)},
            {"reviewers": ROLES, "budget": True, "files": package(3)},
            {"reviewers": ROLES, "budget": 8, "files": package(3) + [{"path": "f00.txt"}]},
            {"reviewers": ROLES, "budget": 8, "files": package(3), "groups": [["f00.txt"]]},
            {"reviewers": ROLES, "budget": 8, "files": package(3), "groups": [["f00.txt", "nope.txt"]]},
            {"reviewers": ROLES, "budget": 8, "files": package(3), "second_pass": {"reviewer": "RV1", "budget": 4}},
        ]
        for d in bad:
            with self.assertRaises(R.PlanError, msg=json.dumps(d)[:100]) as cm:
                R.plan(d)
            self.assertEqual(cm.exception.code, 2)

    def test_too_many_core_files_refused(self):
        with self.assertRaises(R.PlanError) as cm:
            R.plan({"reviewers": ROLES, "budget": 2, "files": package(2, core=("a", "b", "c"))})
        self.assertEqual(cm.exception.code, 3)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "in.json")
            for data, code in (({"reviewers": ROLES, "budget": 8, "files": package(10)}, 0),
                               ({"reviewers": ROLES, "budget": 8, "files": package(40)}, 3),
                               ({"reviewers": ROLES}, 2)):
                with open(p, "w") as f:
                    json.dump(data, f)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(R.main(["--file", p]), code)
            with open(p, "w") as f:
                f.write("{not json")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(R.main(["--file", p]), 2)

class CoreInGroups(unittest.TestCase):  # CC-114: found by reviewer test 5's first plan
    def test_core_file_in_group_is_dropped_and_rest_kept_together(self):
        files = [{"path": "essay.txt", "core": True}, {"path": "ledger.json"}, {"path": "cv.txt"},
                 {"path": "x.txt"}, {"path": "y.txt"}]
        res = R.plan({"reviewers": ["RV1", "RV2"], "budget": 3, "files": files,
                      "groups": [["essay.txt", "ledger.json", "cv.txt"], ["essay.txt", "x.txt"]]})
        self.assertEqual(res["unread"], [])
        holders = [r for r, fs in res["reviewers"].items() if "ledger.json" in fs]
        for r in holders:
            self.assertIn("cv.txt", res["reviewers"][r])
        for fs in res["reviewers"].values():
            self.assertIn("essay.txt", fs)

class SpareRoomUsed(unittest.TestCase):  # CC-115: found by reviewer test 5's first plan
    def test_big_groups_leave_no_idle_budget(self):
        files = [{"path": f"g{i}.txt"} for i in range(7)] + [{"path": f"s{i}.txt"} for i in range(5)]
        groups = [[f"g{i}.txt" for i in range(7)]]
        res = R.plan({"reviewers": ["P1", "P2", "P3"], "budget": 8, "files": files, "groups": groups,
                      "second_pass": {"reviewer": "X", "budget": 3}})
        self.assertEqual(res["unread"], [])
        self.assertTrue(all(len(fs) == 8 for fs in res["reviewers"].values()), res["reviewers"])
        self.assertEqual(len(res["second_pass"]["X"]), 3)
        self.assertTrue(res["groups_kept_together"])
        # extra reads go to the least-read files first
        counts = sorted(len(v) for v in res["readers"].values())
        self.assertLessEqual(counts[-1] - counts[0], 2)

    def test_second_pass_prefers_small_single_reader_units(self):
        files = [{"path": "core.txt", "core": True}] + [{"path": f"g{i}.txt"} for i in range(6)] + \
                [{"path": "a1.txt"}, {"path": "a2.txt"}, {"path": "b1.txt"}, {"path": "b2.txt"}]
        groups = [[f"g{i}.txt" for i in range(6)], ["a1.txt", "a2.txt"], ["b1.txt", "b2.txt"]]
        res = R.plan({"reviewers": ["RV1", "RV2"], "budget": 7, "files": files, "groups": groups,
                      "second_pass": {"reviewer": "RV4b", "budget": 4}})
        self.assertEqual(sorted(res["second_pass"]["RV4b"]), ["a1.txt", "a2.txt", "b1.txt", "b2.txt"])



class AdvM06(unittest.TestCase):
    def test_group_members_must_be_paths(self):  # ADV-M06-12
        for bad in ([1, 2], [["a.md"], "b.md"], ["a.md", None]):
            with self.assertRaises(R.PlanError) as cm:
                R.plan({"reviewers": ["RV1"], "budget": 4, "files": [{"path": "a.md"}, {"path": "b.md"}],
                        "groups": [bad]})
            self.assertEqual(cm.exception.code, 2, bad)

if __name__ == "__main__":
    unittest.main()
