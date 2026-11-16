"""Run a simulated shop from the command line and print what happened.

    python -m clearwise.sim --days 28 --seed 1 --json sim.json
    python -m clearwise.sim --days 56 --compare --seeds 20   # the baselines against ClearWise

A ClearWise run (``model`` or ``fallback``) writes its catalog, recommendations and actions into
a scratch schema in the configured database (``CLEARWISE_DATABASE_URL``, or ``--database-url``)
and drops it afterwards, so it never mixes with real records. Pass ``--keep-schema`` to inspect
the records after the run. Baseline runs (``none``, ``ladder``, ``pacing``) need no database.
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import date
from pathlib import Path
from typing import get_args

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from clearwise.config import get_settings
from clearwise.db import models  # noqa: F401
from clearwise.db.base import Base
from clearwise.sim.compare import compare, format_comparison
from clearwise.sim.report import format_summary
from clearwise.sim.runner import POLICIES, Policy, run_policies
from clearwise.sim.shop import ShopConfig


@contextmanager
def scratch_session(database_url: str, keep: bool) -> Iterator[Session]:
    """A session on a fresh Postgres schema with the app's tables, dropped on exit."""
    schema = f"sim_{uuid.uuid4().hex[:12]}"
    admin = create_engine(database_url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(database_url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(engine)
        with sessionmaker(bind=engine, expire_on_commit=False)() as session:
            yield session
    finally:
        engine.dispose()
        if keep:
            print(f"Kept the run's records in schema {schema}", file=sys.stderr)
        else:
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


DEFAULT_COMPARISON = ("none", "ladder", "pacing", "model")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m clearwise.sim", description="Run a simulated shop and print what happened."
    )
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--seeds",
        type=int,
        default=1,
        metavar="N",
        help="with --compare: pool N seeds, counting up from --seed (each a different catalog and "
        "history); time to converge needs at least 10",
    )
    parser.add_argument(
        "--start",
        type=date.fromisoformat,
        default=date(2026, 1, 5),
        help="first simulated day (default: Monday 2026-01-05)",
    )
    parser.add_argument(
        "--policy",
        choices=POLICIES,
        default="model",
        help="ClearWise as model (overnight curves from the configured demand model) or fallback "
        "(no curves, so every request uses the fallback ladder); or a baseline: none (no "
        "reductions), ladder (a fixed discount per round) or pacing (deeper when sales are "
        "behind the clock)",
    )
    parser.add_argument(
        "--compare",
        nargs="*",
        choices=POLICIES,
        metavar="POLICY",
        help="run several policies on the same days and compare them with no reductions "
        f"(default: {' '.join(DEFAULT_COMPARISON)})",
    )
    parser.add_argument("--shop", type=Path, help="ShopConfig as JSON (default: a bakery counter)")
    parser.add_argument("--products", type=int, help="override the shop's number of products")
    parser.add_argument("--json", type=Path, help="also write the full report as JSON")
    parser.add_argument("--database-url", help="default: CLEARWISE_DATABASE_URL")
    parser.add_argument(
        "--keep-schema", action="store_true", help="keep the scratch schema with the run's records"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log each simulated day")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)

    shop = ShopConfig.model_validate_json(args.shop.read_text()) if args.shop else ShopConfig()
    if args.products is not None:
        shop = ShopConfig.model_validate(shop.model_dump() | {"n_products": args.products})

    policies = [args.policy] if args.compare is None else list(args.compare or DEFAULT_COMPARISON)
    if args.compare is not None and "none" not in policies:
        policies.insert(0, "none")  # the reference every other policy is compared with
    if any(p in get_args(Policy) for p in policies):
        database_url = args.database_url or get_settings().database_url
        session = scratch_session(database_url, args.keep_schema)
    else:
        session = nullcontext()
    if args.seeds < 1 or (args.seeds > 1 and args.compare is None):
        parser.error("--seeds needs --compare and at least one seed")
    with session as db:
        reports = [
            report
            for seed in range(args.seed, args.seed + args.seeds)
            for report in run_policies(
                shop, policies, days=args.days, start=args.start, seed=seed, db=db
            )
        ]
    if args.compare is None:
        report = reports[0]
        print(format_summary(report))
    else:
        report = compare(reports)
        print(format_comparison(report))
    if args.json:
        args.json.write_text(report.model_dump_json(indent=2))
        print(f"\nFull report written to {args.json}", file=sys.stderr)


if __name__ == "__main__":
    main()
