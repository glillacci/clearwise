import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage, formatDiscount, formatPrice, type Schemas } from "../api/client";

type Recommendation = Schemas["RecommendResponse"];
type ActionType = Schemas["ActionRequest"]["action"];

export type Outcome = { action: ActionType; price?: string };

export default function RecommendationCard({
  rec,
  onDone,
}: {
  rec: Recommendation;
  onDone: (outcome: Outcome) => void;
}) {
  const [overriding, setOverriding] = useState(false);
  const [price, setPrice] = useState("");

  const record = useMutation({
    retry: 2,
    mutationFn: async (outcome: Outcome) => {
      const { error } = await api.POST("/api/v1/recommendations/{recommendation_id}/actions", {
        params: { path: { recommendation_id: rec.recommendation_id } },
        body: { action: outcome.action, applied_price: outcome.price ?? null },
      });
      if (error) throw error;
      return outcome;
    },
    onSuccess: onDone,
  });

  const later = rec.plan.slice(1);
  const reduced = rec.recommended_discount > 0;

  return (
    <section className="recommendation" aria-live="polite">
      <div className={reduced ? "label" : "label label-none"}>
        <span className="label-product">{rec.product_name}</span>
        {reduced ? (
          <>
            <span className="label-price">{formatPrice(rec.recommended_price)}</span>
            <span className="label-was">
              Was {formatPrice(rec.base_price)}, {formatDiscount(rec.recommended_discount)}
            </span>
          </>
        ) : (
          <>
            <span className="label-price">No reduction</span>
            <span className="label-was">Keep at {formatPrice(rec.recommended_price)} this round</span>
          </>
        )}
      </div>

      {rec.source === "prior" && (
        <p className="note">Based on a starting estimate: ClearWise hasn’t yet learned how this product sells here.</p>
      )}

      {later.length > 0 && (
        <details className="plan">
          <summary>If it doesn’t sell</summary>
          <ol>
            {later.map((step) => (
              <li key={step.round_label}>
                <span>{step.round_label}</span>
                <span>
                  {step.discount > 0 ? `${formatPrice(step.price)} (${formatDiscount(step.discount)})` : "No reduction"}
                </span>
              </li>
            ))}
          </ol>
        </details>
      )}

      {overriding ? (
        <form
          className="override"
          onSubmit={(e) => {
            e.preventDefault();
            if (Number(price) >= 0 && price !== "") record.mutate({ action: "overridden", price });
          }}
        >
          <label className="field">
            <span>Price you applied</span>
            <input
              inputMode="decimal"
              autoFocus
              required
              pattern="\d+(\.\d{1,2})?"
              placeholder="e.g. 1.50"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          </label>
          <div className="actions">
            <button type="submit" className="primary" disabled={record.isPending}>
              Save price
            </button>
            <button type="button" onClick={() => setOverriding(false)}>
              Back
            </button>
          </div>
        </form>
      ) : (
        <div className="actions">
          <button
            type="button"
            className="primary"
            disabled={record.isPending}
            onClick={() => record.mutate({ action: "applied", price: rec.recommended_price })}
          >
            {reduced ? "Reduced" : "Done"}
          </button>
          <button type="button" disabled={record.isPending} onClick={() => setOverriding(true)}>
            Used a different price
          </button>
          <button type="button" disabled={record.isPending} onClick={() => record.mutate({ action: "skipped" })}>
            Skip
          </button>
        </div>
      )}
      {record.isError && <p className="error">{errorMessage(record.error)}</p>}
    </section>
  );
}
