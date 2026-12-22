#!/usr/bin/env python3
"""Portfolio view across a candidate's applications (mode 16) and offer comparison (mode 17).
Standard library only. No network. Reads the data folder; never writes to it.

Usage:
  sfi_portfolio.py portfolio --root DIR --candidate ID --today YYYY-MM-DD [--now YYYY-MM-DDTHH:MMZ]
                   [--format text|json]
  sfi_portfolio.py offers --file OFFERS.json --today YYYY-MM-DD [--format text|json]

portfolio reads every tracker entry under candidates/<ID>/applications/ and the matching opportunity
record, then lists the applications by deadline (days left by sfi_dates rules) and flags:
  DEADLINE_PASSED   an application still in CONSIDERING, PREPARING or READY_FOR_CANDIDATE_REVIEW
                    whose deadline has passed (by date, or by --now in UTC if given)
  DEADLINE_TODAY    an active application whose deadline falls today: it may already have passed in
                    the deadline's own time zone; compare the UTC time with the candidate's clock
  CLASH             two active applications, deadlines not passed, 7 days apart or less
  TRACKER_MISPLACED a tracker whose own opportunity_id or cycle differs from its folder
  OVERDUE_ACTION    next_action_date has passed
  NO_NEXT_ACTION    an active application with no next action
  REFEREE_LOAD      one referee named on 3 or more active applications (ask early; give them the list)
  REFEREE_LATE      a referee's due date is after the deadline
  STALE_CHECK       the opportunity record was checked more than 30 days ago (re-verify, pack C2)
  NO_OPPORTUNITY    a tracker entry with no opportunity record
Active means CONSIDERING, PREPARING or READY_FOR_CANDIDATE_REVIEW.

offers reads a file the candidate approved:
  {"criteria": {"<name>": weight, ...},          weights from the candidate, summing to 1 (within
                                                 0.01; they are then scaled to sum to exactly 1)
   "offers": [{"offer_id": "...", "name": "...", "accept_by": "YYYY-MM-DD",
               "scores": {"<name>": 0-100, ...},   the candidate's own scores
               "source": "offer letter, 2027-04-02"}]}
and prints each offer's weighted total of the candidate's own scores (two decimals), days left to
accept (ACCEPT_BY_PASSED if negative), and any missing scores. The total is arithmetic on the candidate's inputs. It is not a recommendation and not
a prediction. Exit codes: 0 ok; 1 refused (bad data folder); 2 bad input.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfi_dates  # noqa: E402
import sfi_store  # noqa: E402

ACTIVE = {"CONSIDERING", "PREPARING", "READY_FOR_CANDIDATE_REVIEW"}
CLASH_DAYS = 7
REFEREE_LOAD = 3
STALE_DAYS = 30
OFFER_LABEL = "Weighted total of your own scores and weights. Not a recommendation and not a prediction."


def _date(s, what):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):  # ADV-M05-21
        raise ValueError(f"{what} must be YYYY-MM-DD, got {s!r}")
    try:
        return dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be YYYY-MM-DD, got {s!r}")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _now(s):
    if s is None:
        return None
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z", s):
        raise ValueError(f"now must be YYYY-MM-DDTHH:MMZ (UTC), got {s!r}")
    dt.datetime.strptime(s, "%Y-%m-%dT%H:%MZ")
    return s


def portfolio(root, candidate, today, now=None):
    root = sfi_store.check_root(root)
    sfi_store._require_init(root)
    _date(today, "today")
    now = _now(now)
    if now and now[:10] != today:
        raise ValueError(f"--now {now} is not on --today {today} (both UTC)")
    apps_dir = os.path.join(sfi_store._cand_dir(root, candidate), "applications")
    rows, flags, found = [], [], []
    if os.path.isdir(apps_dir):
        for opp in sorted(os.listdir(apps_dir)):
            odir = os.path.join(apps_dir, opp)
            if opp.startswith(".") or not os.path.isdir(odir):  # ADV-M05-23: stray files are skipped
                continue
            for cycle in sorted(os.listdir(odir)):
                tpath = os.path.join(odir, cycle, "tracker.json")
                if cycle.startswith(".") or not os.path.isfile(tpath):
                    continue
                t = _load(tpath)
                own = (t.get("opportunity_id"), t.get("cycle")) == (opp, cycle)
                if not own:  # ADV-M05-23: use its own ids
                    flags.append({"flag": "TRACKER_MISPLACED", "applications": [f"{opp}/{cycle}"],
                                  "detail": f"tracker says {t.get('opportunity_id')}/{t.get('cycle')}; its own "
                                  "opportunity record is used. Move it with sfi_store"})
                found.append((f"{t.get('opportunity_id')}/{t.get('cycle')}", f"{opp}/{cycle}", own, t))
    for key in dict.fromkeys(k for k, _, _, _ in found):
        same = [x for x in found if x[0] == key]
        # RR6-18: one row per application. ADV-M06-16: the tracker in its own folder wins over a misplaced copy
        keep = next((x for x in same if x[2]), same[0])
        for _, folder, _, t in same:
            if folder != keep[1]:
                flags.append({"flag": "DUPLICATE_TRACKER", "applications": [key],
                              "detail": f"{folder}/tracker.json repeats the ids of {keep[1]}/tracker.json and is left "
                              f"out (its status {t.get('status')}, next action {t.get('next_action')!r} due "
                              f"{t.get('next_action_date')}, updated {t.get('updated_on')}). Ask the candidate which is "
                              "right; "
                              "fix or move it with sfi_store"})
        t = keep[3]
        try:
            opath, _ = sfi_store.target(root, "opportunity", {"opportunity_id": t["opportunity_id"],
                                                              "cycle": t["cycle"]})
        except (KeyError, sfi_store.Refused, ValueError):
            opath = ""
        o = _load(opath) if opath and os.path.isfile(opath) else None
        rows.append(_row(t, o, today, flags, now))
    rows.sort(key=lambda r: (r["deadline_utc"] or "9999", r["opportunity_id"]))
    active = [r for r in rows if r["status"] in ACTIVE and r["deadline_date"] and not r.get("passed")]
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            gap = abs((_date(a["deadline_date"], "d") - _date(b["deadline_date"], "d")).days)
            if gap <= CLASH_DAYS:
                flags.append({"flag": "CLASH", "applications": [a["key"], b["key"]],
                              "detail": f"deadlines {gap} day(s) apart"})
    load = {}
    for r in rows:
        if r["status"] in ACTIVE:
            for ref in r["referees"]:
                load.setdefault(ref, []).append(r["key"])
    for ref, keys in sorted(load.items()):
        if len(keys) >= REFEREE_LOAD:
            flags.append({"flag": "REFEREE_LOAD", "applications": keys,
                          "detail": f"{ref} is named on {len(keys)} active applications"})
    return {"candidate_id": candidate, "today": today, "applications": rows, "flags": flags,
            "note": "Statuses are as recorded. Only the candidate marks an application submitted."}


def _row(t, o, today, flags, now=None):
    key = f"{t['opportunity_id']}/{t['cycle']}"
    row = {"key": key, "opportunity_id": t["opportunity_id"], "cycle": t["cycle"], "status": t["status"],
           "name": o["name"] if o else None, "deadline_date": None, "deadline_utc": None, "days_left": None,
           "next_action": t.get("next_action"), "next_action_date": t.get("next_action_date"),
           "referees": [r["referee_label"] for r in t.get("referees", [])]}
    if o is None:
        flags.append({"flag": "NO_OPPORTUNITY", "applications": [key], "detail": "no opportunity record"})
        return row
    dl = o.get("deadline")
    if dl:
        tz = None if dl.get("timezone_ambiguous") else dl.get("timezone")
        d = sfi_dates.days_left(dl["date"], dl.get("time"), tz, ambiguous=not tz, today=today)
        row.update(deadline_date=d["deadline_date"], days_left=d["days_left"],
                   deadline_utc=d.get("deadline_utc") or d.get("earliest_possible_utc"))
        if d["timezone"] == "AMBIGUOUS":
            row["deadline_note"] = "time zone not confirmed: earliest possible moment used" + (
                f' (the programme wrote "{dl["timezone_as_published"]}")' if dl.get("timezone_as_published") else "")
        if d["time_source"] != "given":
            row["deadline_note"] = (row.get("deadline_note", "") + "; " if row.get("deadline_note") else "") + \
                "time not published: 00:00 used"
        utc = row["deadline_utc"]
        passed = d["status"] == "PASSED" or bool(now and utc and utc <= now)  # ADV-M05-20
        row["passed"] = passed
        if passed and t["status"] in ACTIVE:
            flags.append({"flag": "DEADLINE_PASSED", "applications": [key],
                          "detail": f"deadline {d['deadline_date']} {d['deadline_time']} (UTC {utc})"})
        elif (d["status"] == "DEADLINE_TODAY" or (utc and utc[:10] <= today)) and t["status"] in ACTIVE:
            # RR6-17: also when the deadline falls today in UTC, though it is tomorrow in its own zone
            flags.append({"flag": "DEADLINE_TODAY", "applications": [key],
                          "detail": f"deadline {d['deadline_date']} {d['deadline_time']} {d['timezone']} (UTC {utc}), "
                          "today in its own zone or in UTC. It may "
                          "already have passed; compare with the candidate's own clock" +
                          ("" if now else ", or give --now")})
        for r in t.get("referees", []):
            if r.get("due") and r["due"] > dl["date"]:
                flags.append({"flag": "REFEREE_LATE", "applications": [key],
                              "detail": f"{r['referee_label']} due {r['due']}, after the deadline {dl['date']}"})
    if t["status"] in ACTIVE:
        if not t.get("next_action"):
            flags.append({"flag": "NO_NEXT_ACTION", "applications": [key], "detail": "no next action recorded"})
        if t.get("next_action_date") and t["next_action_date"] < today:
            flags.append({"flag": "OVERDUE_ACTION", "applications": [key],
                          "detail": f"{t.get('next_action')!r} was due {t['next_action_date']}"})
    age = (_date(today, "today") - _date(o["checked_on"], "checked_on")).days
    if age > STALE_DAYS:
        flags.append({"flag": "STALE_CHECK", "applications": [key],
                      "detail": f"opportunity checked {age} days ago ({o['checked_on']}); re-verify"})
    return row


def offers(data, today):
    _date(today, "today")
    if not isinstance(data, dict) or not isinstance(data.get("criteria"), dict) or not isinstance(data.get("offers"), list):
        raise ValueError("file needs a criteria object and an offers list")
    crit = data["criteria"]
    if not crit or not all(isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0 for w in crit.values()):
        raise ValueError("each criterion weight must be a positive number")
    total = sum(crit.values())
    if abs(total - 1) > 0.01:
        raise ValueError(f"weights must sum to 1 (they sum to {total:.4f})")
    rescaled = abs(total - 1) > 1e-9  # ADV-M05-22: scaled so full marks give 100, and said so
    crit = {k: w / total for k, w in crit.items()}
    if not data["offers"]:
        raise ValueError("no offers listed")
    out, seen = [], set()
    for o in data["offers"]:
        if not isinstance(o, dict) or not all(isinstance(o.get(k), str) and o.get(k) for k in ("offer_id", "name", "source")):
            raise ValueError("each offer needs offer_id, name and source (where its terms come from)")
        if o["offer_id"] in seen:
            raise ValueError(f"offer_id {o['offer_id']} appears twice")
        seen.add(o["offer_id"])
        scores = o.get("scores", {})
        if not isinstance(scores, dict):
            raise ValueError(f"{o['offer_id']}: scores must be an object")
        bad = [k for k, v in scores.items() if k not in crit or isinstance(v, bool) or not isinstance(v, (int, float))
               or not 0 <= v <= 100]
        if bad:
            raise ValueError(f"{o['offer_id']}: unknown criterion or score outside 0-100: {', '.join(bad)}")
        missing = sorted(set(crit) - set(scores))
        row = {"offer_id": o["offer_id"], "name": o["name"], "source": o["source"], "missing_scores": missing,
               "weighted_total": None if missing else round(sum(crit[k] * scores[k] for k in crit), 2)}
        if o.get("accept_by"):
            row["accept_by"] = o["accept_by"]
            row["days_to_accept"] = (_date(o["accept_by"], "accept_by") - _date(today, "today")).days
            if row["days_to_accept"] < 0:  # ADV-M05-22
                row["flag"] = "ACCEPT_BY_PASSED"
        out.append(row)
    res = {"today": today, "criteria": crit, "offers": out, "label": OFFER_LABEL}
    totals = sorted(r["weighted_total"] for r in out if r["weighted_total"] is not None)
    if any(b - a < 1 for a, b in zip(totals, totals[1:])):
        res["close_note"] = "Some totals are less than 1 point apart: a small change in a score or weight can swap them"
    if rescaled:
        res["weights_note"] = f"Weights summed to {total:.4f}; each was divided by that sum"
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Portfolio across applications (mode 16) and offer comparison (mode 17).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("portfolio")
    p.add_argument("--root", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--today", required=True)
    p.add_argument("--now", help="Current time in UTC, YYYY-MM-DDTHH:MMZ, to check deadlines that fall today")
    p.add_argument("--format", choices=("text", "json"), default="text")
    q = sub.add_parser("offers")
    q.add_argument("--file", required=True)
    q.add_argument("--today", required=True)
    q.add_argument("--format", choices=("text", "json"), default="text")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "portfolio":
            res = portfolio(a.root, a.candidate, a.today, a.now)
        else:
            res = offers(_load(a.file), a.today)
    except sfi_store.Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.format == "json":
        print(json.dumps(res, indent=1))
    elif a.cmd == "portfolio":
        for r in res["applications"]:
            print(f"{r['deadline_date'] or 'no deadline':10}  {str(r['days_left']):>5} days  {r['status']:26} {r['key']}"
                  + (f"  ({r['deadline_note']})" if r.get("deadline_note") else ""))
        for f in res["flags"]:
            print(f"FLAG {f['flag']}: {', '.join(f['applications'])}: {f['detail']}")
        print(res["note"])
    else:
        for r in res["offers"]:
            tot = r["weighted_total"] if r["weighted_total"] is not None else "incomplete: " + ", ".join(r["missing_scores"])
            print(f"{r['offer_id']}: {tot}" + (f"; accept by {r['accept_by']} ({r['days_to_accept']} days)" if "accept_by" in r else "")
                  + (f"  {r['flag']}" if r.get("flag") else ""))
        for k in ("close_note", "weights_note"):
            if res.get(k):
                print(res[k])
        print(res["label"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
