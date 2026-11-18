import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage, formatDiscount, formatPrice } from "../api/client";
import RecordDetail from "./RecordDetail";

const PAGE_SIZE = 25;
const REFRESH_MS = 30_000;

const ACTION_TEXT: Record<string, string> = {
  applied: "Applied",
  overridden: "Different price",
  skipped: "Skipped",
  none: "No response yet",
};

/** Read-only review for the central team. TODO(review): exception queues and charts. */
export default function ReviewDashboard() {
  const [storeId, setStoreId] = useState("");
  const [source, setSource] = useState<"" | "model" | "prior">("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);

  const filters = { store_id: storeId || undefined, source: source || undefined };

  const summary = useQuery({
    queryKey: ["summary", filters.store_id],
    refetchInterval: REFRESH_MS,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/review/summary", {
        params: { query: { store_id: filters.store_id } },
      });
      if (error) throw error;
      return data;
    },
  });

  const records = useQuery({
    queryKey: ["records", filters, page],
    refetchInterval: REFRESH_MS,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/review/recommendations", {
        params: { query: { ...filters, page, page_size: PAGE_SIZE } },
      });
      if (error) throw error;
      return data;
    },
  });

  const totalPages = records.data ? Math.max(1, Math.ceil(records.data.total / PAGE_SIZE)) : 1;

  return (
    <div className="review">
      <section className="figures" aria-label="Summary">
        {summary.data ? (
          <dl>
            <div>
              <dt>Recommendations</dt>
              <dd>{summary.data.total}</dd>
            </div>
            <div>
              <dt>Average discount</dt>
              <dd>
                {summary.data.average_discount == null ? "–" : formatDiscount(summary.data.average_discount)}
              </dd>
            </div>
            {Object.entries(summary.data.by_action).map(([action, count]) => (
              <div key={action}>
                <dt>{ACTION_TEXT[action] ?? action}</dt>
                <dd>{count}</dd>
              </div>
            ))}
            <div>
              <dt>From a starting estimate</dt>
              <dd>{summary.data.by_source.prior ?? 0}</dd>
            </div>
          </dl>
        ) : summary.isError ? (
          <p className="error">{errorMessage(summary.error)}</p>
        ) : (
          <p className="muted">Loading summary…</p>
        )}
      </section>

      <div className="filters">
        <label className="field inline">
          <span>Store</span>
          <input
            value={storeId}
            placeholder="All stores"
            onChange={(e) => {
              setStoreId(e.target.value.trim());
              setPage(1);
            }}
          />
        </label>
        <label className="field inline">
          <span>Based on</span>
          <select
            value={source}
            onChange={(e) => {
              setSource(e.target.value as typeof source);
              setPage(1);
            }}
          >
            <option value="">Anything</option>
            <option value="model">What the shop has sold</option>
            <option value="prior">A starting estimate</option>
          </select>
        </label>
      </div>

      <div className="review-body">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Store</th>
                <th>Product</th>
                <th className="num">Price</th>
                <th>Response</th>
              </tr>
            </thead>
            <tbody>
              {records.data?.items.map((r) => (
                <tr
                  key={r.id}
                  className={r.id === selected ? "selected" : undefined}
                  onClick={() => setSelected(r.id)}
                  tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && setSelected(r.id)}
                >
                  <td>{new Date(r.created_at).toLocaleString("en-GB", { dateStyle: "short", timeStyle: "short" })}</td>
                  <td>{r.store_id}</td>
                  <td>{r.product_name}</td>
                  <td className="num">
                    {formatPrice(r.recommended_price)}
                    {r.recommended_discount > 0 && <span className="muted"> {formatDiscount(r.recommended_discount)}</span>}
                  </td>
                  <td>{ACTION_TEXT[r.latest_action ?? "none"]}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {records.data?.total === 0 && (
            <p className="muted pad">No recommendations match these filters yet.</p>
          )}
          {records.isError && <p className="error pad">{errorMessage(records.error)}</p>}
          <div className="pager">
            <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="muted">
              Page {page} of {totalPages}
            </span>
            <button type="button" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </div>
        {selected && <RecordDetail id={selected} onClose={() => setSelected(null)} />}
      </div>
    </div>
  );
}
