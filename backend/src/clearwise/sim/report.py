"""What happened in a simulation run, per day and product, and a plain-text summary of it."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel

from clearwise.schemas.recommendation import ActionType, Source
from clearwise.sim.shop import WEEKDAYS, ShopConfig, SimProduct

RoundSource = Source | Literal["baseline"]
"""Where a reduction came from: ClearWise (``model``, or ``prior`` before anything was learned
about the product) or a simulator baseline."""


class RoundRecord(BaseModel):
    round: str
    stock: int
    discount_before: float
    recommended_discount: float
    applied_discount: float
    source: RoundSource
    action: ActionType


class ProductDay(BaseModel):
    product_id: str
    opening_stock: int
    added: int
    """Units from a mid-day restock."""
    sold: int
    sold_reduced: int
    """Units sold at a discount."""
    revenue: float
    revenue_reduced: float
    """Revenue from the units sold at a discount."""
    markdown: float
    """Revenue given up by selling below base price."""
    leftover: int
    """Units unsold at closing: waste."""
    waste_cost: float
    """The leftover units at their unit cost."""
    stocked_value: float
    """Retail value of the day's stock: every unit put out, at base price."""
    lost_sales: int
    """Customers who found it sold out and bought nothing in its category instead."""
    sold_out_at: str | None
    demand_level: float
    """True mean daily units at full price on this day, before footfall and noise."""
    true_expected_demand: list[list[float]]
    """True mean demand per round and ladder discount, as a demand curve would estimate it."""
    rounds: list[RoundRecord]

    @property
    def stocked(self) -> int:
        return self.opening_stock + self.added


class SlotRecord(BaseModel):
    """One time slot of the day, for playing the day back. Lists follow the products' order."""

    time: str
    """When the slot starts. Restocks and reductions happen then, before anything sells."""
    added: list[int]
    """Units put out at the start of the slot: the morning bake or a restock."""
    stock: list[int]
    """On the shelf at the start of the slot, including ``added``."""
    discount: list[float]
    price: list[float]
    sold: list[int]
    """Units sold during the slot, at ``price``."""


class DayReport(BaseModel):
    day: date
    footfall: float
    shock: bool
    products: list[ProductDay]
    timeline: list[SlotRecord]


class SimulationReport(BaseModel):
    seed: int
    policy: str
    """ClearWise as ``model`` (learning from each day) or ``prior`` (never learning beyond its
    priors), or a baseline: ``none`` (no reductions), ``ladder`` or ``pacing``."""
    policy_parameters: dict[str, Any] = {}
    """A baseline's settings (``sim.baselines``)."""
    shop: ShopConfig
    products: list[SimProduct]
    days: list[DayReport]


class Metrics(BaseModel):
    """ADR-0014's metrics for any set of product-days: a day, a product or a whole run, led by
    ADR-0019's net yield."""

    net_yield: float | None
    """The lead metric: revenue minus the cost of the units wasted, as a share of the retail
    value of the stock. 100% would be selling everything at full price with nothing wasted."""
    net_value: float
    """Revenue minus waste cost."""
    stocked_value: float
    """Retail value of the stock: every unit put out, at base price."""
    stocked: int
    sold: int
    sold_reduced: int
    """Units sold at a discount."""
    waste_units: int
    waste_cost: float
    lost_sales: int
    revenue: float
    revenue_reduced: float
    """Revenue from the units sold at a discount."""
    markdown: float
    sell_through: float | None
    """Share of the units stocked that were sold."""
    average_discount: float | None
    """Average discount depth of the units sold at a discount, weighted by their full price."""


def measure(products: Iterable[ProductDay]) -> Metrics:
    products = list(products)
    stocked = sum(p.stocked for p in products)
    sold = sum(p.sold for p in products)
    reduced = sum(p.revenue_reduced for p in products)
    markdown = sum(p.markdown for p in products)
    # Only reduced units give up revenue, so their full-price value is what they took plus that.
    reduced_at_full_price = reduced + markdown
    revenue = sum(p.revenue for p in products)
    waste_cost = sum(p.waste_cost for p in products)
    stocked_value = sum(p.stocked_value for p in products)
    return Metrics(
        net_yield=net_yield(revenue, waste_cost, stocked_value),
        net_value=round(revenue - waste_cost, 2),
        stocked_value=round(stocked_value, 2),
        stocked=stocked,
        sold=sold,
        sold_reduced=sum(p.sold_reduced for p in products),
        waste_units=sum(p.leftover for p in products),
        waste_cost=round(waste_cost, 2),
        lost_sales=sum(p.lost_sales for p in products),
        revenue=round(revenue, 2),
        revenue_reduced=round(reduced, 2),
        markdown=round(markdown, 2),
        sell_through=sold / stocked if stocked else None,
        average_discount=markdown / reduced_at_full_price if reduced_at_full_price > 0 else None,
    )


def net_yield(revenue: float, waste_cost: float, stocked_value: float) -> float | None:
    """Revenue minus waste cost as a share of the stock's retail value (ADR-0019)."""
    return (revenue - waste_cost) / stocked_value if stocked_value > 0 else None


def percent(share: float | None) -> str:
    return "-" if share is None else f"{share:.0%}"


def _row(cells: list[str], widths: list[int]) -> str:
    return "  ".join(
        c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(cells, widths, strict=True))
    )


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(len(header))]
    return [_row(header, widths), *(_row(r, widths) for r in rows)]


def _totals(products: list[ProductDay]) -> list[str]:
    m = measure(products)
    rounds = [r for p in products for r in p.rounds]
    model = sum(r.source == "model" for r in rounds)
    return [
        f"{m.net_yield:.1%}" if m.net_yield is not None else "-",
        str(m.stocked),
        str(m.sold),
        str(m.sold_reduced),
        str(m.waste_units),
        str(m.lost_sales),
        percent(m.sell_through),
        f"{m.revenue:.2f}",
        f"{m.revenue_reduced:.2f}",
        f"{m.markdown:.2f}",
        percent(m.average_discount),
        f"{m.waste_cost:.2f}",
        str(sum(p.sold_out_at is not None for p in products)),
        f"{len(rounds)} ({model} model)",
    ]


COLUMNS = [
    "net yield", "stocked", "sold", "reduced", "waste", "lost", "sell-thru", "revenue",
    "reduced rev", "markdown", "avg disc", "waste cost", "sold out", "reductions",
]  # fmt: skip


def format_summary(report: SimulationReport) -> str:
    shop = report.shop
    lines = [
        f"Simulated {len(report.days)} days at {shop.store_id}: {shop.n_products} products, "
        f"rounds {', '.join(shop.rounds)}, closing {shop.closes}, policy {report.policy}, "
        f"seed {report.seed}",
        "",
    ]
    rows = []
    for day in report.days:
        label = f"{day.day.isoformat()} {WEEKDAYS[day.day.weekday()]}"
        footfall = f"{day.footfall:.2f}" + (" shock" if day.shock else "")
        rows.append([label, footfall, *_totals(day.products)])
    all_days = [p for day in report.days for p in day.products]
    rows.append(["total", "", *_totals(all_days)])
    lines += table(["day", "footfall", *COLUMNS], rows)

    lines += ["", "By product"]
    names = {p.product_id: p for p in report.products}
    rows = []
    for product_id, product in names.items():
        days = [p for p in all_days if p.product_id == product_id]
        rows.append([f"{product_id} {product.name}", f"{product.base_price}", *_totals(days)])
    lines += table(["product", "price", *COLUMNS], rows)
    lines += ["", NET_YIELD_NOTE]
    return "\n".join(lines)


NET_YIELD_NOTE = (
    "net yield: revenue minus the unit cost of what was wasted, as a share of the retail value "
    "of everything stocked (ADR-0019)."
)
