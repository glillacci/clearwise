"""Run a simulated shop from the command line and print what happened.

    python -m clearwise.sim --days 28 --seed 1 --json sim.json

The run writes its catalog, recommendations and actions into a scratch schema in the configured
database (``CLEARWISE_DATABASE_URL``, or ``--database-url``) and drops it afterwards, so it
never mixes with real records. Pass ``--keep-schema`` to inspect the records after the run.
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from clearwise.config import get_settings
from clearwise.db import models  # noqa: F401
from clearwise.db.base import Base
from clearwise.sim.report import format_summary
from clearwise.sim.runner import run_simulation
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m clearwise.sim", description="Run a simulated shop and print what happened."
    )
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--start",
        type=date.fromisoformat,
        default=date(2026, 1, 5),
        help="first simulated day (default: Monday 2026-01-05)",
    )
    parser.add_argument(
        "--policy",
        choices=["model", "fallback"],
        default="model",
        help="model: overnight curves from the configured demand model; "
        "fallback: no curves, so every request uses the fallback ladder",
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

    database_url = args.database_url or get_settings().database_url
    with scratch_session(database_url, args.keep_schema) as db:
        report = run_simulation(
            db, shop, days=args.days, start=args.start, seed=args.seed, policy=args.policy
        )
    print(format_summary(report))
    if args.json:
        args.json.write_text(report.model_dump_json(indent=2))
        print(f"\nFull report written to {args.json}", file=sys.stderr)


if __name__ == "__main__":
    main()
