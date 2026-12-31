"""Demand simulator (ADR-0014): simulated shops that drive the real recommend code path.

- ``shop``: shop configuration and the generated catalog, with true demand parameters.
- ``demand``: true customer demand, slot by slot (``ShopDemand``).
- ``baselines``: pricing policies to compare ClearWise with (a fixed ladder, a pacing rule).
- ``runner``: runs a shop day by day through ClearWise's services (``run_simulation``) or a
  baseline (``run_baseline``).
- ``report``: what happened, per day and product, and its metrics.
- ``compare``: policies run on the same days, measured against a shop that never reduces.
- ``regression``: the short comparison CI runs, checked against ``benchmarks/regression.json``.
- ``hosted_demo``: fills the hosted demo app's database with simulated trading history.
- ``replay``: records a week for the public demo page in ``demo/``.

Run it with ``python -m clearwise.sim`` (or ``make sim``).
"""
