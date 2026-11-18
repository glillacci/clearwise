import { useQuery } from "@tanstack/react-query";

import { api, errorMessage, formatDiscount, formatPrice, type Schemas } from "../api/client";

const ACTION_TEXT: Record<string, string> = {
  applied: "Applied the recommended price",
  overridden: "Used a different price",
  skipped: "Skipped",
};

export default function RecordDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const detail = useQuery({
    queryKey: ["record", id],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/review/recommendations/{recommendation_id}", {
        params: { path: { recommendation_id: id } },
      });
      if (error) throw error;
      return data;
    },
  });

  if (detail.isPending) return <aside className="detail muted">Loading…</aside>;
  if (detail.isError) return <aside className="detail error">{errorMessage(detail.error)}</aside>;

  const d = detail.data;
  const response = d.response as unknown as Schemas["RecommendResponse"];
  const request = d.request as unknown as Schemas["RecommendRequest"];

  return (
    <aside className="detail" aria-label="Recommendation details">
      <div className="detail-head">
        <h2>{response.product_name}</h2>
        <button type="button" className="link" onClick={onClose}>
          Close
        </button>
      </div>
      <dl className="facts">
        <dt>Store</dt>
        <dd>{d.store_id}</dd>
        <dt>Colleague</dt>
        <dd>{d.user_id}</dd>
        <dt>Stock entered</dt>
        <dd>
          {request.stock}, dated {request.expiry_date}
        </dd>
        <dt>Based on</dt>
        <dd>{d.source === "model" ? `What the shop has sold (model version ${d.model_version ?? "unknown"})` : "A starting estimate"}</dd>
        {response.unit_cost != null && (
          <>
            <dt>Waste costed at</dt>
            <dd>{formatPrice(response.unit_cost)} a unit</dd>
          </>
        )}
        <dt>Response time</dt>
        <dd>{Math.round(d.latency_ms)} ms</dd>
      </dl>

      <h3>Plan</h3>
      <ol className="plan-list">
        {response.plan.map((s) => (
          <li key={s.round_label}>
            <span>{s.round_label}</span>
            <span>{s.discount > 0 ? `${formatPrice(s.price)} (${formatDiscount(s.discount)})` : "No reduction"}</span>
          </li>
        ))}
      </ol>
      {response.expected_value != null && response.baseline_value != null && (
        <p className="muted">
          {/* Records from before waste was costed (no unit_cost) expected takings alone. */}
          {response.unit_cost != null ? "Expected takings less the cost of waste" : "Expected takings"}{" "}
          {formatPrice(response.expected_value)}, against{" "}
          {formatPrice(response.baseline_value)} without reducing further.
        </p>
      )}

      <h3>What happened</h3>
      {d.actions.length === 0 ? (
        <p className="muted">The colleague hasn’t responded yet.</p>
      ) : (
        <ul className="plan-list">
          {d.actions.map((a) => (
            <li key={a.id}>
              <span>{new Date(a.created_at).toLocaleTimeString("en-GB", { timeStyle: "short" })}</span>
              <span>
                {ACTION_TEXT[a.action] ?? a.action}
                {a.applied_price ? `, ${formatPrice(a.applied_price)}` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
