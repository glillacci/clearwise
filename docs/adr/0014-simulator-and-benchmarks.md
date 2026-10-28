# 0014. A demand simulator for development, testing and benchmarks

- Status: proposed
- Date: 2026-10-28

## Context and problem statement

The learning approach (ADR-0008, ADR-0009) is hard to evaluate in a real shop: each day happens once, so a policy cannot be compared with what an alternative would have done. Mistakes cost the shop real money and waste. Public retail datasets rarely contain clearance reductions at batch level.

## Decision drivers

- Validate learning, censoring and exploration before they reach a shop.
- Catch regressions in CI.
- Publish reproducible, honest benchmarks to build credibility.

## Decision outcome

Proposed: the repository includes a simulator from the start.

- Simulates bakery-like shops: intraday demand profiles, day-of-week effects, shop-wide footfall shocks, price response, demand drift over time, sell-outs, and mid-day additions.
- Shops are configurable (number of products, rounds, ladder, deadline rules), and true parameters are known, so learning accuracy can be measured directly.
- Runs the real recommend code path, not a copy.
- **Baselines:** no reductions; a fixed reduction ladder; a PID-style pacing rule ("by 4pm, X% should be sold; if behind, deepen the reduction").
- **Metrics:** waste units and cost, revenue recovered, average discount depth, sell-through, and time to converge after a cold start or a demand shift.
- A short simulation runs in CI as a regression test; longer benchmark runs are published with each release.

### Consequences

- Good: the learning loop can be developed and tuned safely.
- Good: benchmark results double as documentation and evidence for adopters.
- Bad: simulator assumptions can flatter the model that shares them. Simulated shops should include behaviour the model does not capture (e.g. cross-product substitution, non-Poisson overdispersion) to keep results honest.

## More information

Status is proposed until confirmed.
