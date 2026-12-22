#!/usr/bin/env python3
"""Date arithmetic for SFI (FR-B6). Standard library only. No network.

Commands:
  days-left --deadline YYYY-MM-DD [--time HH:MM] (--tz IANA/Zone | --tz-ambiguous) [--today YYYY-MM-DD]
      Whole days from today to the deadline date, and the deadline in UTC when the zone is known.
      With --tz-ambiguous the result says the time zone is unknown and gives the earliest possible
      UTC moment (UTC+14), so planning can use the worst case.
      Leave out --time when the programme publishes none: the script then uses 00:00 (the earliest
      moment of the day) and says so in time_source. It never assumes a published time.
  add-days --date YYYY-MM-DD --days N
      The date N days after (or, with a negative N, before) the given date, with its weekday. Use it to
      propose run or reminder dates; never count days by hand (M07 slice P4).
  months-between --from YYYY-MM[-DD] --to YYYY-MM[-DD]
      Months between two dates, two ways, so a programme's own counting rule can be applied (M09, SK-10):
      completed_months (whole months passed, both end dates counted: 1 Jan to 31 Dec is 12) and
      calendar_months_inclusive (every calendar month touched, both ends included). A month-only start
      is its 1st day; a month-only end is its last day (M10, RV10-03). Pass the end date yourself (for a current role, today's date).
  months-total --range FROM:TO [--range FROM:TO ...]
      Totals over several ranges: completed months (each range alone), completed months with touching ranges
      joined, and calendar months touched (each counted once). Refuses ranges that overlap. Use it for
      "total months of work experience".
  age-on --birth YYYY-MM-DD --on YYYY-MM-DD
      Age in completed years on a date (for age limits). A 29 February birthday counts from 1 March
      in non-leap years. Programmes may count differently: check the rule's wording.

If --today is left out, the computer's local date is used and the output says so.
Output is JSON. Exit codes: 0 ok, 2 bad input.
"""
import argparse
import datetime as dt
import re
import json
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _date(s, name):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):  # ADV-M05-21: one form only
        raise ValueError(f"{name} must be YYYY-MM-DD, got {s!r}")
    try:
        return dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be YYYY-MM-DD, got {s!r}")


def days_left(deadline, time=None, tz=None, ambiguous=False, today=None):
    d = _date(deadline, "deadline")
    time_src = "given"
    if time is None:  # never invent a published time: plan for the earliest moment of the day
        time, time_src = "00:00", "not published: earliest moment of the day (00:00) used. Confirm the time"
    try:
        hh, mm = (int(x) for x in time.split(":"))
        t = dt.time(hh, mm)
    except (ValueError, AttributeError):
        raise ValueError(f"time must be HH:MM (00:00-23:59), got {time!r}")
    if bool(tz) == bool(ambiguous):
        raise ValueError("give exactly one of --tz or --tz-ambiguous")
    today_src = "given"
    if today is None:
        today, today_src = dt.date.today(), "computer local date (not given)"
    else:
        today = _date(today, "today")
    out = {"deadline_date": d.isoformat(), "deadline_time": t.strftime("%H:%M"), "time_source": time_src,
           "today": today.isoformat(),
           "today_source": today_src, "days_left": (d - today).days}
    if tz:
        try:
            z = ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown IANA time zone {tz!r}")
        local = dt.datetime.combine(d, t, tzinfo=z)
        out.update(timezone=tz, deadline_utc=local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
    else:
        earliest = dt.datetime.combine(d, t, tzinfo=dt.timezone(dt.timedelta(hours=14)))
        out.update(timezone="AMBIGUOUS",
                   earliest_possible_utc=earliest.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
                   warning="Time zone unknown. Confirm it on the official page. Plan for the earliest moment.")
    if out["days_left"] < 0:
        out["status"] = "PASSED"
    elif out["days_left"] == 0:
        out["status"] = "DEADLINE_TODAY"
    else:
        out["status"] = "FUTURE"
    return out


def age_on(birth, on):
    b, o = _date(birth, "birth"), _date(on, "on")
    if o < b:
        raise ValueError("--on is before --birth")
    years = o.year - b.year
    try:
        bday = b.replace(year=o.year)
    except ValueError:  # 29 February in a non-leap year
        bday = dt.date(o.year, 3, 1)
    if o < bday:
        years -= 1
    return {"birth": b.isoformat(), "on": o.isoformat(), "age_completed_years": years}


def add_days(date, days):
    if isinstance(days, bool) or not isinstance(days, int) or abs(days) > 36600:
        raise ValueError("days must be a whole number between -36600 and 36600")
    try:
        r = _date(date, "date") + dt.timedelta(days=days)
    except OverflowError:  # ADV-M07-14
        raise ValueError("the result is outside the dates this script can handle (years 1 to 9999)") from None
    return {"date": date, "days": days, "result": r.isoformat(), "weekday": r.strftime("%A")}


def _ym(s, name):
    """A date given as YYYY-MM-DD or YYYY-MM. A month alone means the 1st of that month."""
    if isinstance(s, str) and re.fullmatch(r"\d{4}-\d{2}", s):
        s += "-01"
    return _date(s, name)


def _ym_end(s, name):
    """The last day of a period. A month alone (YYYY-MM) means the last day of that month (RV10-03)."""
    if isinstance(s, str) and re.fullmatch(r"\d{4}-\d{2}", s):
        y, m = int(s[:4]), int(s[5:7])
        if not 1 <= m <= 12:
            raise ValueError(f"{name}: {s!r} is not a real month")
        nxt = _date(f"{y + (m == 12):04d}-{m % 12 + 1:02d}-01", name) if y < 9999 or m < 12 else None
        if nxt is None:
            raise ValueError(f"{name}: {s!r} is outside the dates this script can handle")
        return nxt - dt.timedelta(days=1)
    return _date(s, name)


def months_between(start, end):
    """RV10-03 (M10): both ends count. The end date is the last day of the period, so 1 Jan to 31 Dec is 12 months."""
    a, b = _ym(start, "from"), _ym_end(end, "to")
    if b < a:
        raise ValueError("--to is before --from")
    if b == dt.date.max:  # RV11-01 (M11): one more day does not exist
        raise ValueError("--to is outside the dates this script can handle")
    after = b + dt.timedelta(days=1)
    whole = (after.year - a.year) * 12 + (after.month - a.month) - (1 if after.day < a.day else 0)
    inclusive = (b.year - a.year) * 12 + (b.month - a.month) + 1
    return {"from": a.isoformat(), "to": b.isoformat(), "completed_months": whole,
            "calendar_months_inclusive": inclusive,
            "note": "Both end dates count. A month alone as the end means its last day. Programmes count differently. "
                    "Use the programme's own wording to choose one."}


def months_total(ranges):
    spans = []
    for r in ranges:
        if not isinstance(r, str) or r.count(":") != 1:
            raise ValueError(f"range must look like 2022-06:2022-09, got {r!r}")
        f, t = r.split(":")
        m = months_between(f, t)
        spans.append((_ym(f, "from"), _ym_end(t, "to"), m["completed_months"]))
    spans.sort()
    for (a1, b1, _), (a2, b2, _) in zip(spans, spans[1:]):
        if a2 <= b1:  # RV10-03: the same day twice is an overlap
            raise ValueError(f"ranges overlap: {a1}:{b1} and {a2}:{b2}")
    # Ranges that touch (the next starts the day after the last ends) are joined, so a part month at the join is
    # not lost, and each calendar month is counted once.
    joined = []
    for a, b, _ in spans:
        if joined and a <= joined[-1][1] + dt.timedelta(days=1):
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    months = set()
    for a, b, _ in spans:
        y, m = a.year, a.month
        while (y, m) <= (b.year, b.month):
            months.add((y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return {"ranges": [{"from": a.isoformat(), "to": b.isoformat(), "completed_months": m} for a, b, m in spans],
            "total_completed_months": sum(m for _, _, m in spans),
            "total_completed_months_joined": sum(months_between(a.isoformat(), b.isoformat())["completed_months"]
                                                 for a, b in joined),
            "total_calendar_months_inclusive": len(months),
            "note": "Both end dates count; a month alone as an end means its last day. total_completed_months adds "
                    "each range alone, so a part month at a join is lost. total_completed_months_joined first joins "
                    "ranges that touch. total_calendar_months_inclusive counts every calendar month touched, once. "
                    "Programmes count differently. Use the programme's wording."}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("days-left")
    p.add_argument("--deadline", required=True)
    p.add_argument("--time", help="HH:MM as published. Leave out if the programme gives no time")
    p.add_argument("--tz")
    p.add_argument("--tz-ambiguous", action="store_true")
    p.add_argument("--today")
    r = sub.add_parser("add-days")
    r.add_argument("--date", required=True)
    r.add_argument("--days", required=True, type=int)
    m1 = sub.add_parser("months-between")
    m1.add_argument("--from", dest="start", required=True)
    m1.add_argument("--to", required=True)
    m2 = sub.add_parser("months-total")
    m2.add_argument("--range", action="append", required=True)
    q = sub.add_parser("age-on")
    q.add_argument("--birth", required=True)
    q.add_argument("--on", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "days-left":
            res = days_left(a.deadline, a.time, a.tz, a.tz_ambiguous, a.today)
        elif a.cmd == "add-days":
            res = add_days(a.date, a.days)
        elif a.cmd == "months-between":
            res = months_between(a.start, a.to)
        elif a.cmd == "months-total":
            res = months_total(a.range)
        else:
            res = age_on(a.birth, a.on)
    except (ValueError, OverflowError) as exc:  # RV12-13 (M12): a date at the end of the calendar is a plain error
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
