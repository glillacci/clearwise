# 0002. Initial scope: clearance pricing for perishable products

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

"Retail optimisation" covers forecasting, replenishment, pricing, markdowns, assortment, space planning and labour scheduling. Each is a substantial project. Trying to cover several at once would produce a broad tool that half-works, which is the fastest way to lose the trust of early adopters.

## Decision drivers

- A narrow tool that clearly works builds more credibility than a broad one.
- The first users are small independent shops, such as a bakery with 20 to 30 products.
- The problem should deliver visible value (less waste, more recovered revenue) within weeks.

## Considered options

1. Clearance pricing for perishable products with expiry dates
2. Demand forecasting and replenishment
3. General markdown optimisation (e.g. fashion clearance)

## Decision outcome

Chosen option: "Clearance pricing for perishable products with expiry dates".

The core decision is: during a reduction round, how far should a specific batch of stock be reduced, given what is left, how many rounds remain, and the deadline?

Domain features that shape the design:

- **Decisions are per batch, not per product.** A batch expiring today may be reduced while a later batch of the same product stays at full price. Reduced units mostly cannibalise full-price sales rather than creating new demand.
- **The day is a sequence of reduction rounds** (e.g. 2pm, 4pm, 6pm), each re-planned on the stock actually remaining.
- **Deadlines differ by date type.** Use-by products cannot be sold after their date (UK and EU); best-before products can, so leftovers may go to donation, staff sale or next-day sale rather than waste. Leftover handling is configurable.

### Consequences

- Good: a focused problem with clear success metrics (waste, sell-through, recovered revenue).
- Good: the round-based workflow produces the feedback data the learning approach needs (see ADR-0008).
- Bad: retailers wanting forecasting or replenishment must look elsewhere for now. Expansion will be decided in future ADRs.
