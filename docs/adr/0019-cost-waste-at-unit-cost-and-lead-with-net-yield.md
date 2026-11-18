# 0019. Cost waste at the product's unit cost, and lead with net yield

- Status: proposed
- Date: 2026-11-18

## Context and problem statement

ADR-0009's objective is revenue plus a configured value for what is left at the deadline. With the default of −0.05 a unit, about 2% of a bakery product's price, the optimiser treated what the shop paid for its stock as sunk, so throwing a unit away cost it almost nothing. At the last round it often kept 25–50% off and wasted the rest, where clearing at 75% off would have been better for a shop that cares what its waste costs.

The simulator's metrics (ADR-0014) hid this. On the benchmark scenario (`backend/benchmarks/regression.json`), ClearWise recovered 23.1% of the value at risk against 23.2% for a fixed reduction ladder, a tie, while wasting 13,191 units against 11,922. Recovery counts revenue only, and waste counts units only. A policy can improve either by giving up the other, and neither says whether the trade was worth it.

## Decision drivers

- What the shop gains from reducing is revenue taken plus the cost of waste avoided. The objective and the metric should both count both.
- One lead metric, so that a change that wastes more to recover more, or the reverse, is judged in money and not argued from two numbers.
- The metric should be comparable across shops and runs of different sizes, and need no reference run.
- Shops know a product's cost better than any rule of thumb, but not every catalog will have it.

## Considered options

1. Keep the objective and metrics as they are
2. A shop-wide waste cost per unit through the existing `salvage_value_per_unit` setting
3. The product's unit cost as the waste cost in the objective, with net yield as the lead metric

## Decision outcome

Chosen option: "The product's unit cost as the waste cost, with net yield as the lead metric".

- **Objective.** Each unit left at the deadline costs the product's unit cost, so the optimiser maximises expected revenue minus the cost of waste, plus salvage (`domain/optimiser.py`). The salvage value stays, now as a value on top of the unit cost: negative for a disposal cost, positive for a donation or staff-sale value.
- **Unit cost.** Products have a `unit_cost`: what the shop pays for a unit. It is set through the catalog CSV or the admin screens. A product without one is costed at `CLEARWISE_DEFAULT_UNIT_COST_SHARE` of its base price (default 0.35). Each recommendation stores the unit cost it was computed with, and its expected and baseline values are net of waste cost.
- **Lead metric: net yield.** Revenue minus waste cost (units wasted at unit cost), as a share of the retail value of everything stocked (units put out at base price). 100% would be selling everything at full price and wasting nothing. Every policy on the same simulated days faces the same stock, so the shares compare directly, with no reference run.
- **Secondary metrics.** Recovery, waste, sell-through, average discount and lost sales stay in reports and comparisons, as views of how a policy got its net yield.
- **Time to converge** (ADR-0014) is measured on net yield above the no-reductions shop's, on the same days. Measuring that gain rather than net yield itself takes out what moves every policy alike, such as demand drift. The tolerance is 3 points of retail value, which keeps the baselines, which don't learn, settled from the start over 10 seeds.
- **Regression check.** CI fails on net yield (one point of tolerance) and time to converge. Waste and recovery are still recorded in the benchmark file so their changes show in review, but they no longer fail the check on their own.

### Consequences

- Good: ClearWise now leads the benchmark: 66.0% net yield against 65.0% for the ladder and 64.5% for pacing, wasting 8,666 units against 11,922. Before, it was at 64.5%.
- Good: the trade between margin and waste is made with the shop's own costs, per product: thin-margin products clear deeper and earlier than high-margin ones.
- Good: one number to judge a change by, in money terms.
- Bad: recovery falls slightly (21.9% against 23.1%): some revenue is given up to waste less. That is the intended trade, and net yield counts it.
- Bad: a product without a unit cost is costed at a default share, which may be far from its real margin. Catalogs should carry unit costs.
- Bad: the regression check no longer catches a change that wastes much more on its own if net yield holds. Such a change still shows in the benchmark file's diff.
- Neutral: the ingest contract and admin data gain a field, and the database a column (migration 0005).

## Pros and cons of the options

### Keep the objective and metrics as they are

- Good: no change.
- Bad: the optimiser keeps under-reducing at the last round, and the metrics keep showing a tie where the shop is worse off.

### A shop-wide waste cost per unit

- Good: no schema change; the setting already exists.
- Bad: one amount for every product, so cheap products are reduced too hard and expensive ones too little. On the benchmark, −0.90 a unit (35% of an average price) scored 65.9% net yield and 22.1% recovery, against 66.2% and 22.4% for each product's own cost.
- Bad: no lead metric; the waste-against-recovery argument remains.

### The product's unit cost and net yield

- Good: as above.
- Bad: needs the cost in the catalog, or a default share in its absence.

## More information

The objective was chosen with a sweep on the benchmark scenario (42 days, 10 seeds), with waste costed at a share `k` of each product's base price. The simulator's true unit cost is 0.35 of price.

| Waste cost in the objective | Net yield | Recovery | Waste (units) |
|---|---|---|---|
| −0.05 a unit (before) | 64.5% | 23.1% | 13,191 |
| k = 0.10 | 64.6% | 23.1% | 12,866 |
| k = 0.20 | 65.6% | 22.8% | 10,486 |
| k = 0.35 (unit cost) | 66.2% | 22.4% | 8,662 |
| k = 0.50 | 66.5% | 21.6% | 7,357 |
| −0.90 a unit, flat | 65.9% | 22.1% | 8,362 |
| Fixed ladder | 65.0% | 23.2% | 11,922 |
| Pacing rule | 64.5% | 19.8% | 10,833 |

Costing waste above its real cost (k = 0.50) scores slightly higher still. This is because the model still overestimates late-day demand, especially before it has learned a product, so an inflated cost partly offsets that bias. Fixing the estimate is the right lever, not inflating the cost. The implemented version scores 66.0% rather than the sweep's 66.2% because it keeps the −0.05 salvage value on top of the unit cost.

Refines ADR-0009's objective and ADR-0014's metrics; neither is otherwise changed.
