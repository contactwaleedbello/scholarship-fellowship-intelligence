#!/usr/bin/env python3
"""Compute a fit result from a rubric and per-criterion scores (FR-C6, FR-C7, FR-C10). Stdlib only.

The model judges each criterion score (0-100) and writes the evidence and judgment. This script does
the arithmetic, so the total, band and minimum checks are never hand-computed (NFR-7).

Usage:
  sfi_fit.py compute --rubric rubric.json --draft draft.json [--out fit.json]
      draft = a fit-result without total, band, label and below_minimum. The script adds them,
      validates the full record and prints it.
  sfi_fit.py check --rubric rubric.json --fit fit.json
      Re-computes and compares. Exit 1 if the stored total, band or below_minimum differ.

Rules:
  - The draft must score every rubric criterion exactly once, and nothing else.
  - total = sum(weight x score), rounded half-up to one decimal place.
  - band from the directive cut-offs 85 / 70 / 55 (provisional, not calibrated).
  - below_minimum lists criteria scored under the programme's published minimum_score. The band is
    not changed by this; the summary must say which minimum is missed.
Exit codes: 0 ok, 1 mismatch or invalid record, 2 usage error.
"""
import argparse
import json
import os
import sys
sys.dont_write_bytecode = True  # never write __pycache__ into the skill folder
from decimal import Decimal, ROUND_HALF_UP

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfi_validate as V  # noqa: E402

LABEL = "Provisional fit score. Not a probability of acceptance."
COMPUTED = ("total", "band", "label", "below_minimum")


class FitError(ValueError):
    pass


def compute(rubric, scores):
    """Return (total, band, below_minimum) for scores [{criterion_id, score}] against a rubric."""
    errs = V.validate(rubric, "rubric")
    if errs:
        raise FitError("rubric is invalid: " + "; ".join(errs))
    crit = {c["criterion_id"]: c for c in rubric["criteria"]}
    got = [s["criterion_id"] for s in scores]
    if len(got) != len(set(got)):
        raise FitError("each criterion may be scored once")
    missing, extra = sorted(set(crit) - set(got)), sorted(set(got) - set(crit))
    if missing or extra:
        raise FitError(f"scores do not match the rubric (missing {missing}, not in rubric {extra})")
    total = sum(Decimal(str(crit[s["criterion_id"]]["weight"])) * Decimal(str(s["score"])) for s in scores)
    total = float(total.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    below = sorted(s["criterion_id"] for s in scores
                   if "minimum_score" in crit[s["criterion_id"]] and s["score"] < crit[s["criterion_id"]]["minimum_score"])
    return total, V.band_for(total), below


def complete(rubric, draft):
    present = [k for k in COMPUTED if k in draft]
    if present:
        raise FitError(f"draft must not contain computed fields {present}; the script sets them")
    if draft.get("rubric_id") != rubric.get("rubric_id"):
        raise FitError("draft rubric_id does not match the rubric")
    for k in ("opportunity_id", "cycle"):
        if k in rubric and draft.get(k) != rubric[k]:
            raise FitError(f"draft {k} does not match the rubric")
    if not isinstance(draft.get("scores"), list) or not all(isinstance(s, dict) for s in draft["scores"]):
        raise FitError("draft.scores must be a list of objects")
    total, band, below = compute(rubric, draft["scores"])
    rec = dict(draft, total=total, band=band, label=LABEL)
    if below:
        rec["below_minimum"] = below
    errs = V.validate(rec, "fit-result")
    if errs:
        raise FitError("completed record is invalid: " + "; ".join(errs))
    return rec


def check(rubric, fit):
    errs = V.validate(fit, "fit-result")
    if errs:
        return ["fit record is invalid: " + "; ".join(errs)]
    if fit["rubric_id"] != rubric.get("rubric_id"):
        return ["fit rubric_id does not match the rubric"]
    total, band, below = compute(rubric, fit["scores"])
    out = []
    if abs(fit["total"] - total) > 0.05:
        out.append(f"total {fit['total']} differs from computed {total}")
    if fit["band"] != band:
        out.append(f"band {fit['band']} differs from computed {band}")
    if sorted(fit.get("below_minimum", [])) != below:
        out.append(f"below_minimum {fit.get('below_minimum', [])} differs from computed {below}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["compute", "check"])
    ap.add_argument("--rubric", required=True)
    ap.add_argument("--draft")
    ap.add_argument("--fit")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        with open(a.rubric, encoding="utf-8") as f:
            rubric = V.load_json(f)
        src = a.draft if a.command == "compute" else a.fit
        if not src:
            print("error: compute needs --draft; check needs --fit", file=sys.stderr)
            return 2
        with open(src, encoding="utf-8") as f:
            rec = V.load_json(f)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        if a.command == "compute":
            out = complete(rubric, rec)
            text = json.dumps(out, indent=1, ensure_ascii=False)
            if a.out:
                with open(a.out, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
            print(text)
            return 0
        problems = check(rubric, rec)
    except FitError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # malformed input must not crash
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for p in problems:
        print("MISMATCH: " + p)
    print("OK: fit result matches the rubric" if not problems else "FAILED")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
