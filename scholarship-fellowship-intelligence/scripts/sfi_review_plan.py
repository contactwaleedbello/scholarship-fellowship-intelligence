#!/usr/bin/env python3
"""Plan who reads which file in a review, when a package is too large for every reviewer to read all of it.
Standard library only. No network. Reads one JSON file; prints the plan.

Usage:
  python3 -I sfi_review_plan.py --file PLAN_INPUT.json [--format text|json]

Input:
  {"reviewers": ["RV1", "RV2", "RV3", "RV4"],     reviewers who read package files (not RV4b)
   "budget": 8,                                   most files one reviewer may open
   "files": [{"path": "essay.txt", "core": true},  core: read by every reviewer (the application text)
             {"path": "budget.csv"}, ...],
   "groups": [["budget.csv", "budget-rules.txt"]], files that must be read together by the same reviewer;
                                                  core files in a group are dropped from it (everyone reads them)
   "second_pass": {"reviewer": "RV4b", "budget": 4}}  optional: RV4b's extra files

Rules (review-protocol.md §4a, decision M06-D2):
  1. Every file is read by at least one reviewer. If the planner finds no plan within the budget, it refuses
     (exit 3) and gives a budget that works. The planner is greedy: a smaller budget may also be possible
     by hand. Nothing is left unread silently.
  2. Core files go to every reviewer.
  3. Each group goes whole to at least one reviewer. Groups that share a file are not merged (M06 CC-122):
     the shared file is simply read by each reviewer who holds one of those groups.
  4. Spare budget gives a second reader to the groups and files with one reader, in input order; room still
     left takes single files with the fewest readers (each group already has one reader of the whole group).
  5. The second-pass reviewer gets whole groups that give a second reader to the most single-reader files
     within its budget, then single files with the fewest readers.
The plan is deterministic: the same input gives the same plan. Exit codes: 0 plan; 2 bad input;
3 no plan found that covers every file within the budget.
"""
import argparse
import json
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder


class PlanError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _units(paths, groups):
    """Each distinct group is a unit (M06 CC-122: groups that share a file are not merged); every file in no
    group is a unit of its own. Keeps input order."""
    units, seen = [], set()
    for g in groups:
        u = list(dict.fromkeys(g))
        key = frozenset(u)
        if len(u) >= 2 and key not in seen and not any(key < frozenset(x) for x in groups):
            seen.add(key)
            units.append(u)
    grouped = {p for u in units for p in u}
    return units + [[p] for p in paths if p not in grouped]


def _cost(u, have):
    """Files of unit u that a reviewer who already reads `have` must add."""
    return [p for p in u if p not in have]


def _check(data):
    if not isinstance(data, dict):
        raise PlanError(2, "input must be a JSON object")
    revs, budget, files = data.get("reviewers"), data.get("budget"), data.get("files")
    if not isinstance(revs, list) or not revs or not all(isinstance(r, str) and r for r in revs) \
            or len(set(revs)) != len(revs):
        raise PlanError(2, "reviewers must be a list of distinct names")
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise PlanError(2, "budget must be a whole number of files, 1 or more")
    if not isinstance(files, list) or not files or not all(isinstance(f, dict) and isinstance(f.get("path"), str)
                                                           and f["path"] for f in files):
        raise PlanError(2, "files must be a list of objects with a path")
    paths = [f["path"] for f in files]
    if len(set(paths)) != len(paths):
        raise PlanError(2, "a file is listed twice")
    groups = data.get("groups", [])
    # ADV-M06-12: every member must be a path (a number or a list used to crash with exit 1)
    if not isinstance(groups, list) or not all(isinstance(g, list) and len(g) >= 2
                                               and all(isinstance(p, str) for p in g) for g in groups):
        raise PlanError(2, "groups must be lists of two or more paths")
    unknown = sorted({p for g in groups for p in g} - set(paths))
    if unknown:
        raise PlanError(2, "groups name files not in files: " + ", ".join(unknown))
    core = [f["path"] for f in files if f.get("core") is True]
    # M06 CC-114: a core file in a group is already read by every reviewer, so it is dropped from the group and
    # the rest of the group stays together (protocol §4a groups each essay with the ledger and the CV).
    groups = [r for r in ([p for p in g if p not in core] for g in groups) if len(r) >= 2]
    sp = data.get("second_pass")
    if sp is not None and (not isinstance(sp, dict) or not isinstance(sp.get("reviewer"), str)
                           or isinstance(sp.get("budget"), bool) or not isinstance(sp.get("budget"), int)
                           or sp["budget"] < 0 or sp["reviewer"] in revs):
        raise PlanError(2, "second_pass needs a reviewer not in reviewers and a budget of 0 or more")
    return revs, budget, paths, groups, core, sp


def plan(data):
    revs, budget, paths, groups, core, sp = _check(data)
    if len(core) > budget:
        raise PlanError(3, f"{len(core)} core files do not fit a budget of {budget}. Raise the budget to "
                        f"{len(core)} or more, or mark fewer files core")
    rest = [p for p in paths if p not in core]
    units = _units(rest, groups)
    room = budget - len(core)
    big = [u for u in units if len(u) > room]
    if big:
        raise PlanError(3, f"a group of {max(len(u) for u in big)} files does not fit beside the {len(core)} core "
                        f"file(s) within a budget of {budget}. Raise the budget to {len(core) + max(len(u) for u in big)} "
                        "or split the group")
    reads = _first_readers(units, revs, budget, core)
    if reads is None:
        need = _min_budget(units, revs, budget, core, len(paths))
        # ADV-M06-13: the planner is greedy, so say what it found, not that no plan exists
        raise PlanError(3, f"No plan found by the planner for {len(paths)} files, {len(revs)} reviewers and {budget} "
                        f"files each. A budget of {need} works. Raise the budget or add a reviewer")
    readers = {p: [r for r in revs if p in reads[r]] for p in paths}
    # 2. second readers with spare room, in input order: a reviewer that does not yet hold the whole unit
    for u in units:
        cands = [r for r in revs if not set(u) <= set(reads[r])
                 and budget - len(reads[r]) >= len(_cost(u, reads[r]))]
        if cands and sum(1 for r in revs if set(u) <= set(reads[r])) < 2:
            r = max(cands, key=lambda x: (budget - len(reads[x]) - len(_cost(u, reads[x])), -revs.index(x)))
            for p in _cost(u, reads[r]):
                reads[r].append(p)
                readers[p].append(r)
    # 2b. M06 CC-115: room left over takes single files with the fewest readers. Every group already has a
    # reader of the whole group, so an extra reader of one of its files adds coverage without splitting it.
    _fill(rest, readers, {r: budget - len(reads[r]) for r in revs}, reads, revs)
    out = {"reviewers": {r: reads[r] for r in revs}, "budget": budget}
    # 3. second pass: whole units covering the most single-reader files, then single files
    if sp:
        extra, left = [], sp["budget"]
        # CC-115: choose whole units that give a second reader to as many single-reader files as fit (exact 0/1
        # knapsack; ties go to the earlier units, so the plan stays deterministic)
        for u in _best_units(units, readers, left):
            for p in _cost(u, extra):
                if left > 0:
                    extra.append(p)
                    left -= 1
                    readers[p].append(sp["reviewer"])
        sp_reads = {sp["reviewer"]: extra}
        _fill(rest, readers, {sp["reviewer"]: left}, sp_reads, [sp["reviewer"]])
        out["second_pass"] = sp_reads
    out["readers"] = {p: readers[p] for p in paths}
    out["unread"] = [p for p in paths if not readers[p]]
    out["single_reader"] = [p for p in paths if len(readers[p]) == 1]
    every = {**out["reviewers"], **out.get("second_pass", {})}
    out["groups_kept_together"] = all(any(set(u) <= set(fs) for fs in every.values()) for u in units if len(u) > 1)
    out["note"] = ("Every file has at least one reader. Files with one reader rest on that reviewer alone; "
                   "say so in the final report")
    return out


def _best_units(units, readers, cap):
    """Units, in input order, that maximise the files with exactly one reader, within cap files."""
    best = {0: (0, ())}  # files used -> (value, unit indexes)
    for i, u in enumerate(units):
        v = sum(1 for p in u if len(readers[p]) == 1)
        if v == 0 or len(u) > cap:
            continue
        for used, (val, idx) in sorted(best.items(), reverse=True):
            n = used + len(u)
            if n <= cap and (n not in best or val + v > best[n][0]):
                best[n] = (val + v, idx + (i,))
    val, idx = max(best.values(), key=lambda x: (x[0], [-k for k in x[1]]))
    return [units[i] for i in idx]


def _fill(files, readers, room, reads, who):
    """Give each reviewer's spare room to the files with the fewest readers that it does not already read."""
    for r in who:
        while room[r] > 0:
            cands = [p for p in files if p not in reads[r]]
            if not cands:
                break
            p = min(cands, key=lambda x: (len(readers[x]), files.index(x)))
            reads[r].append(p)
            readers[p].append(r)
            room[r] -= 1


def _first_readers(units, revs, budget, core):
    """Give every unit one reader who holds it whole. Largest units first; each goes to the reviewer that must
    add the fewest files for it (shared files are reused), then the one with most room. None if it cannot fit."""
    reads = {r: list(core) for r in revs}
    for i in sorted(range(len(units)), key=lambda k: (-len(units[k]), k)):
        u = units[i]
        if any(set(u) <= set(reads[r]) for r in revs):
            continue
        fits = [r for r in revs if budget - len(reads[r]) >= len(_cost(u, reads[r]))]
        if not fits:
            return None
        r = min(fits, key=lambda x: (len(_cost(u, reads[x])), -(budget - len(reads[x])), revs.index(x)))
        reads[r].extend(_cost(u, reads[r]))
    return reads


def _min_budget(units, revs, budget, core, n_files):
    """Smallest budget with which the first-reader step covers every unit."""
    b = budget + 1
    while _first_readers(units, revs, b, core) is None and b < len(core) + n_files:
        b += 1
    return b


def main(argv=None):
    ap = argparse.ArgumentParser(description="Plan which reviewer reads which file (review-protocol.md §4a).")
    ap.add_argument("--file", required=True)
    ap.add_argument("--format", choices=("text", "json"), default="text")
    a = ap.parse_args(argv)
    try:
        with open(a.file, encoding="utf-8") as f:
            data = json.load(f)
        res = plan(data)
    except PlanError as e:
        print(f"error: {e.message}", file=sys.stderr)
        return e.code
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.format == "json":
        print(json.dumps(res, indent=1))
        return 0
    for r, fs in res["reviewers"].items():
        print(f"{r} ({len(fs)}/{res['budget']}): {', '.join(fs)}")
    for r, fs in res.get("second_pass", {}).items():
        print(f"{r} (second pass): {', '.join(fs) or 'no files'}")
    print(f"Files with one reader: {', '.join(res['single_reader']) or 'none'}")
    print(res["note"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
