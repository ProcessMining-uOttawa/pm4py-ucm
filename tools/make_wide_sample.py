"""Generate the wide sample web/samples/ClaimsWide.csv and its layout (#183).

One row per insurance claim, one timestamp column per milestone: the shape
ERP and case-management exports often have. Deterministic (seed 183).

    python tools/make_wide_sample.py

Behaviour, so the mined model has something to show:
* every claim is submitted; small claims (under 500) are fast-tracked
  without an assessment about half the time;
* an assessment has a start (``assessment_started``) and a performer
  (``assessed_by``); about a quarter of assessed claims are rejected;
* approved claims are approved by a manager (``approved_by``) and almost
  all paid; a fast-tracked claim is approved and paid in the same minute
  (a tie, ordered by the milestone list);
* ``channel``, ``region`` and ``amount`` are case attributes.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "samples" / "ClaimsWide.csv"
LAYOUT = ROOT / "web" / "samples" / "ClaimsWide.wide.json"
N = 400


def _fmt(t):
    return t.strftime("%Y-%m-%d %H:%M") if t else ""


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from pm4py_ucm.util.wide import wide_layout

    rng = random.Random(183)
    assessors = [f"Assessor {i}" for i in range(1, 7)]
    managers = ["Manager A", "Manager B", "Manager C"]
    rows = []
    t0 = datetime(2026, 1, 5, 8, 0)
    for i in range(1, N + 1):
        channel = rng.choices(["Web", "Phone", "Broker"], [5, 3, 2])[0]
        region = rng.choice(["North", "South", "East", "West"])
        amount = round(rng.lognormvariate(7.0, 0.9), 2)
        sub = t0 + timedelta(minutes=rng.randint(0, 60 * 24 * 120))
        start = done = by = appr = appr_by = rej = paid = None
        fast = amount < 500 and rng.random() < 0.5
        if fast:
            appr = sub + timedelta(hours=rng.uniform(1, 30))
            appr_by = "Auto"
            paid = appr                                  # same minute: a tie
        else:
            start = sub + timedelta(hours=rng.uniform(2, 72))
            done = start + timedelta(hours=rng.uniform(0.5, 6))
            by = rng.choice(assessors)
            if rng.random() < 0.25 + (0.1 if channel == "Broker" else 0):
                rej = done + timedelta(hours=rng.uniform(1, 48))
            else:
                appr = done + timedelta(hours=rng.uniform(2, 96))
                appr_by = rng.choice(managers)
                if rng.random() < 0.96:
                    paid = appr + timedelta(days=rng.uniform(1, 10))
        rows.append({
            "claim_id": f"CLM-{i:04d}", "channel": channel, "region": region,
            "amount": amount, "submitted_at": _fmt(sub),
            "assessment_started": _fmt(start), "assessed_at": _fmt(done),
            "assessed_by": by or "", "approved_at": _fmt(appr),
            "approved_by": appr_by or "", "rejected_at": _fmt(rej),
            "paid_at": _fmt(paid)})
    cols = list(rows[0])
    with OUT.open("w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(cols) + "\n")
        for r in rows:
            fh.write(",".join(str(r[c]) for c in cols) + "\n")
    layout = wide_layout("claim_id", [
        "submitted_at",
        {"column": "assessed_at", "activity": "assessed",
         "start": "assessment_started", "resource": "assessed_by"},
        {"column": "approved_at", "resource": "approved_by"},
        "rejected_at", "paid_at"])
    LAYOUT.write_text(json.dumps(layout, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.name} ({N} claims) and {LAYOUT.name}")


if __name__ == "__main__":
    main()
