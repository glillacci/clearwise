# 0009. Decide prices with receding-horizon dynamic programming and posterior sampling

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

At each reduction round, ClearWise must recommend a price for a batch of stock, given the stock remaining, the rounds left, the deadline and the business rules. The demand model (ADR-0008) is uncertain, especially early on, so decisions must also gather information without breaking the retailer's rules.

## Decision drivers

- Sub-second responses at the shelf.
- Hard business constraints: price ladder, price floors, no price increases, deadline.
- Exploration that is safe and proportionate to uncertainty.
- Explainable output: a price now plus a plan.

## Considered options

1. Receding-horizon dynamic programming (model-predictive control) with Thompson sampling
2. Receding-horizon DP on the posterior mean, with no explicit exploration
3. Heuristic pacing rules (e.g. PID on sell-through)

## Decision outcome

Chosen option: "Receding-horizon dynamic programming with Thompson sampling".

- **State:** units remaining per batch. **Stages:** the remaining rounds of the day. **Actions:** prices on the retailer's ladder, never above the current price.
- **Demand per interval** is Poisson with the rate from ADR-0008, so expected sales at each stock level are computed exactly.
- **Objective:** revenue, plus the value of leftovers at the deadline according to configuration (waste cost for use-by products; donation, staff sale or next-day sale value for best-before products).
- **Batches of the same product:** reduced units are assumed to sell first, cannibalising full-price demand rather than adding to it. This assumption is documented in the code and can be refined later.
- **Receding horizon:** the full plan is computed, only the current round's price is applied, and the next round re-plans on the stock actually left. This is model-predictive control.
- **Thompson sampling:** at each request, one parameter set is drawn from the posterior and the DP is solved with it. Uncertain products therefore get varied recommendations, which supplies the price variation the model needs to learn its price response; confident products get stable recommendations. Exploration can never break business rules, because the constraints are enforced by the DP whatever parameters are sampled.
- The response returns the price to apply now, the full plan and a `recommendation_id`.

### Consequences

- Good: the optimiser is small and fast; for one product in one store, the state space is tiny.
- Good: exploration is built in, without a separate bandit system.
- Bad: identical inputs can produce different recommendations. This must be explained in the UI and documentation, and the sampled parameters stored in the record so every recommendation is reproducible.
- Bad: cross-product effects (e.g. reducing one bread affecting another) are ignored. Cross-product optimisation with OR-Tools or HiGHS is deferred.

## Pros and cons of the options

### DP on the posterior mean

- Good: deterministic and simpler.
- Bad: the model may never see enough price variation to learn its price response.

### Pacing rules

- Good: simple and explainable.
- Bad: no look-ahead and poor handling of hard constraints with only a few rounds per day. Kept as a benchmark baseline (ADR-0014).

## More information

- Open question: whether the action can reduce only part of a batch (e.g. "reduce 6 of 10 units"), or always the whole batch in the first version.
