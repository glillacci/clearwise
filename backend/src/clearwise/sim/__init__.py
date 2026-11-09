"""Demand simulator (ADR-0014): simulated shops that drive the real recommend code path.

- ``shop``: shop configuration and the generated catalog, with true demand parameters.
- ``demand``: true customer demand, slot by slot (``ShopDemand``).
- ``runner``: runs a shop day by day through ClearWise's services (``run_simulation``).
- ``report``: what happened, per day and product.

Run it with ``python -m clearwise.sim`` (or ``make sim``).
"""
