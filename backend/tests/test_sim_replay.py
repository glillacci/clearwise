"""The recording behind the public demo page. Pure: no database."""

from datetime import date

from clearwise.sim.replay import replay
from clearwise.sim.runner import run_policies
from clearwise.sim.shop import ShopConfig


def test_the_recording_holds_the_days_after_the_warm_up_and_no_hidden_truth() -> None:
    shop = ShopConfig(n_products=4)
    reports = run_policies(shop, ["none", "ladder"], days=3, start=date(2026, 1, 5))
    data = replay(reports, warm_up=1)

    assert [d["date"] for d in data["days"]] == ["2026-01-06", "2026-01-07"]
    assert all(set(p) == {"name", "category", "price"} for p in data["products"])
    for day, recorded in zip(reports[0].days[1:], data["days"], strict=True):
        assert set(recorded["timeline"]) == {"none"}  # the ladder is only in the results
        last = recorded["timeline"]["none"][-1]
        assert sum(last["stock"]) - sum(last["sold"]) == recorded["results"]["none"]["waste"]
        assert recorded["results"]["none"]["waste"] == sum(p.leftover for p in day.products)
