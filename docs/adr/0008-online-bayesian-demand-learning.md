# 0008. Learn demand online with a dynamic Gamma-Poisson model

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

The first users are small shops, such as an independent bakery with 20 to 30 products. They will never have the sales history needed to train a good demand model offline, and many have no usable till exports at all. The original design was predict-then-optimise: train demand models offline, precompute demand curves nightly, and use a rule-based reduction ladder when no curve exists. For small shops that would mean running on fallbacks indefinitely.

We need a demand model that starts with sensible behaviour on day one and improves from each shop's own outcomes.

## Decision drivers

- Useful from day one with no history.
- Learns from the data a small shop actually produces.
- Adapts as demand changes (seasons, new competitors, recipe changes).
- Cheap enough to update daily for millions of store-products at large retailers.
- Explainable and testable.

## Considered options

1. Online Bayesian updating of a small dynamic Gamma-Poisson model
2. Predict-then-optimise with offline-trained models and a fallback ladder
3. Model-free reinforcement learning of the pricing policy
4. Bandit over a fixed set of reduction ladders

## Decision outcome

Chosen option: "Online Bayesian updating of a small dynamic Gamma-Poisson model".

### Model

For product *i* in time slot *s* on day *d*, units sold between two rounds are modelled as

    y ~ Poisson(lambda_i * e)
    e = profile_s * exp(-theta_i * discount) * footfall_d * dow_d

where `lambda_i` is the product's base demand rate, `profile_s` its share of daily demand in the slot, `theta_i` its price response, `footfall_d` a shop-wide factor for the day, and `dow_d` a day-of-week factor.

- **Base rate.** `lambda_i ~ Gamma(alpha, beta)`. Given the exposure `e`, the update is conjugate: `alpha += y`, `beta += e`.
- **Forgetting.** Before each day's update, both parameters are multiplied by a discount factor `delta` (e.g. 0.95 to 0.99). This keeps the mean but widens the uncertainty, so old evidence fades with an effective memory of roughly `1 / (1 - delta)` days. This plays the role of a Kalman filter's process noise, adapted to count data (West and Harrison's dynamic generalised linear models).
- **Price response.** `theta_i` is represented on a small discrete grid (e.g. 5 to 9 values) with a category prior. Each grid point keeps its own Gamma posterior for `lambda_i`, and the grid weights are updated with the negative binomial marginal likelihood. The posterior stays cheap and exact enough.
- **Footfall.** A shop-level factor, estimated from total sales against expected sales across all products, so a quiet day is not misread as every product becoming less popular. It also pools evidence across products. For today's decisions, footfall comes from the day-of-week prior, updated from the rounds already completed.
- **Intraday profile.** Taken from category defaults initially. Learning it per shop is deferred.

### Priors replace the fallback ladder

Day-one parameters come from category defaults and the owner's setup answers (e.g. "about how many of these do you sell on a normal day?"). Opt-in pooled priors across ClearWise deployments may come later. There is no separate fallback system: a model with only priors produces conservative, ladder-like behaviour, which fades as evidence accumulates. At large retailers, existing offline models can supply strong priors, which makes predict-then-optimise a special case of this design rather than a separate path.

### Observations come from the round workflow

- Stock entered at one round, plus any additions, minus stock entered at the next round, is the number sold in between at the price in force.
- **Mid-day additions** (e.g. a fresh batch from the oven) are recorded so they are not mistaken for negative sales.
- A **closing count** of leftovers observes the final interval.
- **Sell-outs are censored observations**: if a product sold out before the next round, demand was at least the stock. These are handled by assumed density filtering (computing the posterior moments under the censored likelihood and matching a Gamma).
- Learning uses the **price actually applied**, including colleague overrides (ADR-0007), not the recommended price.

### Consequences

- Good: works for a 30-product bakery with no till integration.
- Good: one architecture from the smallest shop to the largest retailer.
- Good: model state per product is a handful of numbers, so it is cheap to store, cache and update.
- Good: no model registry or offline training pipeline needed initially; MLflow is dropped from the stack.
- Bad: the closing count becomes an important part of the workflow; without it, the final interval of the day is unobserved.
- Bad: the price-response grid and censoring approximation need validation (ADR-0014).

## Pros and cons of the options

### Predict-then-optimise with offline models

- Good: strong accuracy where rich history exists.
- Bad: small shops would run on fallbacks indefinitely; needs a training pipeline and model registry from the start.

### Model-free reinforcement learning

- Good: no demand model to specify.
- Bad: needs far more decisions than a small shop generates; cannot share what it learns across products; unsafe exploration while it learns.

### Bandit over fixed ladders

- Good: very simple.
- Bad: learns slowly, and does not adapt the decision to the stock actually left.

## More information

- ADR-0009 describes how the posterior is used to make decisions.
- Open question: whether small bakeries will reliably record a closing count, and what the model should do on days they don't.
- A future ADR may add an outer loop that tunes the waste penalty towards an owner-set waste target (integral control). Descoped for now.
