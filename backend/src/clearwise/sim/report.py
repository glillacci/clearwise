"""What happened in a simulation run, per day and product, and a plain-text summary of it."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from clearwise.schemas.recommendation import ActionType, Source
from clearwise.sim.shop import WEEKDAYS, ShopConfig, SimProduct


class RoundRecord(BaseModel):
    round: str
    stock: int
    discount_before: float
    recommended_discount: float
    applied_discount: float
    source: Source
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
    markdown: float
    """Revenue given up by selling below base price."""
    leftover: int
    """Units unsold at closing: waste."""
    waste_cost: float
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


class DayReport(BaseModel):
    day: date
    footfall: float
    shock: bool
    products: list[ProductDay]


class SimulationReport(BaseModel):
    seed: int
    policy: str
    """``model`` (overnight curves from the configured demand model) or ``fallback`` (none)."""
    shop: ShopConfig
    products: list[SimProduct]
    days: list[DayReport]


def _row(cells: list[str], widths: list[int]) -> str:
    return "  ".join(
        c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(cells, widths, strict=True))
    )


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(len(header))]
    return [_row(header, widths), *(_row(r, widths) for r in rows)]


def _totals(products: list[ProductDay]) -> list[str]:
    stocked = sum(p.stocked for p in products)
    sold = sum(p.sold for p in products)
    reduced = sum(p.sold_reduced for p in products)
    rounds = [r for p in products for r in p.rounds]
    model = sum(r.source == "model" for r in rounds)
    return [
        str(stocked),
        str(sold),
        str(reduced),
        str(sum(p.leftover for p in products)),
        str(sum(p.lost_sales for p in products)),
        f"{sold / stocked:.0%}" if stocked else "-",
        f"{sum(p.revenue for p in products):.2f}",
        f"{sum(p.markdown for p in products):.2f}",
        f"{sum(p.waste_cost for p in products):.2f}",
        str(sum(p.sold_out_at is not None for p in products)),
        f"{len(rounds)} ({model} model)",
    ]


COLUMNS = [
    "stocked", "sold", "reduced", "waste", "lost", "sell-thru",
    "revenue", "markdown", "waste cost", "sold out", "recommendations",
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
    lines += _table(["day", "footfall", *COLUMNS], rows)

    lines += ["", "By product"]
    names = {p.product_id: p for p in report.products}
    rows = []
    for product_id, product in names.items():
        days = [p for p in all_days if p.product_id == product_id]
        rows.append([f"{product_id} {product.name}", f"{product.base_price}", *_totals(days)])
    lines += _table(["product", "price", *COLUMNS], rows)
    return "\n".join(lines)
