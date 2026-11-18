# 0018. Learn each product's intraday profile, as one demand rate per interval of the day

- Status: proposed
- Date: 2026-11-16

## Context and problem statement

ADR-0008 models the units sold between two rounds as Poisson with rate `lambda_i * profile_s * ...`, where `profile_s` is the product's share of daily demand in the slot. It takes the profile from category defaults and defers learning it per shop.

A prototype of that model on the simulator (ADR-0014) showed that the profile matters more than anything else in the model. On the benchmark scenario, with the true profile the model recovered about 23% of the value at risk, level with a fixed reduction ladder. With a flat profile it recovered 10%: a pastry that sells three quarters of its day before 10:00 was expected to keep selling all afternoon, so it was reduced too late. Category defaults close to the simulator's would score well there for the wrong reason, and a real shop's categories are whatever its owner typed.

## Decision drivers

- Useful for a shop whose categories ClearWise knows nothing about.
- Learned from the counts the round workflow already produces (ADR-0008).
- Keeps the update conjugate, cheap and exact enough.

## Considered options

1. One demand rate per interval of the day, each with its own Gamma posterior
2. Category default profiles, as in ADR-0008
3. A base rate with a separately learned vector of interval shares

## Decision outcome

Chosen option: "One demand rate per interval of the day". This replaces the "Intraday profile" point of ADR-0008; the rest of that ADR stands.

- The reduction rounds cut the trading day into **intervals**: opening to the first round, each round to the next, and the last round to closing. These are exactly the stretches between two counts.
- Units sold of product *i* in interval *s* are `y ~ Poisson(rate_is * factor_d * exp(theta_i * discount))`, where `rate_is` is the product's demand in that interval at full price on a normal day, and `factor_d` the shop-wide factor for the day. The product's daily demand is the sum of its rates, and its profile is their proportions, so there is no separate `lambda_i` or `profile_s`.
- Each rate has its own Gamma posterior for each value of the `theta` grid. Updates, forgetting and the censored update for sell-outs are those of ADR-0008, applied to the interval an observation falls in. The grid weights are shared by a product's intervals.
- **Prior:** the product's expected daily units, spread over the intervals in proportion to their length, with each interval's rate held loosely. A product therefore starts with a flat profile and the model learns its shape within days.
- An observation that covers several intervals, because a round's count was missed, is shared between them in proportion to what each was expected to sell, and does not update the `theta` weights. If it ended in a sell-out it is left out.
- Thompson sampling (ADR-0009) draws a `theta` and a rate for each remaining interval.
- Model state is stored with the interval boundaries it was learned for. If a store's rounds or opening hours change, its products start again from their priors.

### Consequences

- Good: no category defaults to maintain, and nothing to flatter the model in the simulator. From a flat start, the prototype recovered 22% on the benchmark scenario, against 23% when started from the true profile.
- Good: still a handful of numbers per product (two per interval and grid point).
- Bad: evidence is no longer pooled across a product's intervals, so each rate has less data behind it. The last intervals of the day are mostly observed at a discount or as sell-outs, which is where the price response is hardest to separate from the level.
- Bad: the profile is only as fine as the rounds. Demand within an interval is taken as even.
- Bad: changing a store's rounds discards what was learned.

## Pros and cons of the options

### Category default profiles

- Good: sensible from the first day where the category is known and its default is right.
- Bad: wrong for any product that differs from its category, with no way to correct it; needs a maintained set of categories and defaults.

### A base rate with learned interval shares

- Good: keeps one base rate per product, pooling evidence about the level.
- Bad: the shares are not conjugate with the Poisson likelihood once sell-outs and discounts are involved. A first attempt with heuristic share updates recovered 18%.

## More information

- Measured with a prototype policy on the scenario in `backend/benchmarks/regression.json` (42 days, 10 seeds). The implementation is `backend/src/clearwise/domain/posterior.py`; through the real recommend path it recovers 23.1% on that scenario, against 23.2% for the fixed ladder and 5.1% for the demand curves it replaces, with 13,191 units wasted against 11,922 and 27,395.
- Not yet implemented from ADR-0008: the shop-wide footfall factor for a day, and updating today's factor from the rounds already completed. In the prototype neither improved recovery in the form tried (footfall from total sales against expected: about one point worse). The day-of-week factor is implemented and was worth about two points.
- Open question: whether a product's profile should carry over, rescaled, when a store changes its rounds.
