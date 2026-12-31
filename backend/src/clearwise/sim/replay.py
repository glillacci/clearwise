"""Record a simulated shop for the public demo page in ``demo/``.

    python -m clearwise.sim.replay ../demo/data.js

ClearWise first learns the shop for ``--warm-up`` days, then the next ``--days`` are recorded,
next to the same days with no reductions and with a fixed ladder. The page only plays the file
back, so it needs no server. The file holds what a shop would see, not the simulator's truth.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from clearwise.config import get_settings
from clearwise.sim.__main__ import scratch_session
from clearwise.sim.regression import DEFAULT_FILE
from clearwise.sim.report import DayReport, SimulationReport, measure
from clearwise.sim.runner import run_policies
from clearwise.sim.shop import ShopConfig

POLICIES = ("none", "ladder", "model")
PLAYED = ("none", "model")
"""Policies shown slot by slot; the others only appear in the daily results."""


def replay(reports: list[SimulationReport], warm_up: int) -> dict[str, Any]:
    """The recorded days of ``reports``, which are the same shop and days under each policy."""
    first = reports[0]
    return {
        "seed": first.seed,
        "warmUpDays": warm_up,
        "closes": first.shop.closes,
        "rounds": first.shop.rounds,
        "products": [
            {"name": p.name, "category": p.category, "price": float(p.base_price)}
            for p in first.products
        ],
        "days": [
            {
                "date": first.days[i].day.isoformat(),
                "results": {r.policy: _results(r.days[i]) for r in reports},
                "timeline": {
                    r.policy: [slot.model_dump() for slot in r.days[i].timeline]
                    for r in reports
                    if r.policy in PLAYED
                },
            }
            for i in range(warm_up, len(first.days))
        ],
    }


def _results(day: DayReport) -> dict[str, float]:
    m = measure(day.products)
    return {
        "waste": m.waste_units,
        "wasteCost": m.waste_cost,
        "revenue": m.revenue,
        "stockedValue": m.stocked_value,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m clearwise.sim.replay")
    parser.add_argument("out", type=Path, help="the JavaScript file to write")
    parser.add_argument("--warm-up", type=int, default=28, help="days learned before recording")
    parser.add_argument("--days", type=int, default=7, help="days recorded")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    start = date(2026, 1, 5)
    with scratch_session(get_settings().database_url, keep=False) as db:
        reports = run_policies(
            ShopConfig(),
            POLICIES,
            days=args.warm_up + args.days,
            start=start,
            seed=args.seed,
            db=db,
        )
    data = replay(reports, args.warm_up)
    benchmark = json.loads(DEFAULT_FILE.read_text())
    data["benchmark"] = {
        "days": benchmark["scenario"]["days"],
        "seeds": benchmark["scenario"]["seeds"],
        "netYield": {p: benchmark["expected"][p]["net_yield"] for p in POLICIES},
    }
    # A script rather than JSON, so the page also works opened from disk.
    args.out.write_text(f"window.REPLAY = {json.dumps(data, separators=(',', ':'))};\n")
    last = start + timedelta(days=args.warm_up + args.days - 1)
    print(f"Recorded {args.days} days to {last} in {args.out}")


if __name__ == "__main__":
    main()
