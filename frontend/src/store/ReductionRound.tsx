import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage, formatDiscount, formatPrice, type Schemas } from "../api/client";
import { getDevUser } from "../api/devUser";
import { currentRoundIndex, newId, todayIso } from "./ids";
import ProductSearch from "./ProductSearch";
import RecommendationCard, { type Outcome } from "./RecommendationCard";

type Product = Schemas["ProductOut"];
type Recommendation = Schemas["RecommendResponse"];
type DoneItem = { rec: Recommendation; outcome: Outcome };

const OUTCOME_TEXT: Record<Outcome["action"], string> = {
  applied: "Reduced",
  overridden: "Different price",
  skipped: "Skipped",
};

/** The store colleague's loop: find product, enter stock, get price, record what was done. */
export default function ReductionRound() {
  const storeId = getDevUser().storeId!;
  const [sessionId] = useState(newId);
  const [roundIndex, setRoundIndex] = useState<number | null>(null);
  const [product, setProduct] = useState<Product | null>(null);
  const [stock, setStock] = useState("");
  const [expiry, setExpiry] = useState(todayIso);
  const [currentDiscount, setCurrentDiscount] = useState(0);
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [done, setDone] = useState<DoneItem[]>([]);

  const config = useQuery({
    queryKey: ["config"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/config");
      if (error) throw error;
      return data;
    },
  });
  const rounds = config.data?.rounds ?? [];
  const round = roundIndex ?? currentRoundIndex(rounds);

  const recommend = useMutation({
    retry: 2, // safe: the request_id makes retries idempotent
    mutationFn: async (body: Schemas["RecommendRequest"]) => {
      const { data, error } = await api.POST("/api/v1/recommendations", { body });
      if (error) throw error;
      return data;
    },
    onSuccess: setRec,
  });

  const reset = () => {
    setProduct(null);
    setStock("");
    setExpiry(todayIso());
    setCurrentDiscount(0);
    setRec(null);
    recommend.reset();
  };

  if (config.isPending) return <p className="muted pad">Loading store settings…</p>;
  if (config.isError) return <p className="error pad">{errorMessage(config.error)}</p>;

  return (
    <div className="store">
      <div className="round-bar">
        <label className="field inline">
          <span>Round</span>
          <select value={round} onChange={(e) => setRoundIndex(Number(e.target.value))}>
            {rounds.map((label, i) => (
              <option key={label} value={i}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <span className="muted">{done.length} done this round</span>
      </div>

      {rec ? (
        <RecommendationCard
          rec={rec}
          onDone={(outcome) => {
            setDone((items) => [{ rec, outcome }, ...items]);
            reset();
          }}
        />
      ) : product ? (
        <form
          className="stock-form"
          onSubmit={(e) => {
            e.preventDefault();
            recommend.mutate({
              request_id: newId(),
              store_id: storeId,
              product_id: product.id,
              expiry_date: expiry,
              stock: Number(stock),
              round_index: round,
              current_discount: currentDiscount,
              channel: "web",
              round_session_id: sessionId,
            });
          }}
        >
          <div className="chosen">
            <strong>{product.name}</strong>
            <span className="muted">Full price {formatPrice(product.base_price)}</span>
            <button type="button" className="link" onClick={reset}>
              Change
            </button>
          </div>
          <label className="field">
            <span>How many are on the shelf with this date?</span>
            <input
              inputMode="numeric"
              pattern="\d*"
              required
              autoFocus
              value={stock}
              onChange={(e) => setStock(e.target.value.replace(/\D/g, ""))}
            />
          </label>
          <div className="two-up">
            <label className="field">
              <span>Date on the pack</span>
              <input type="date" required value={expiry} onChange={(e) => setExpiry(e.target.value)} />
            </label>
            <label className="field">
              <span>Already reduced?</span>
              <select value={currentDiscount} onChange={(e) => setCurrentDiscount(Number(e.target.value))}>
                {config.data.discount_ladder.map((d) => (
                  <option key={d} value={d}>
                    {d === 0 ? "No" : formatDiscount(d)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <button type="submit" className="primary wide" disabled={recommend.isPending || stock === ""}>
            {recommend.isPending ? "Working it out…" : "Get price"}
          </button>
          {recommend.isError && <p className="error">{errorMessage(recommend.error)}</p>}
        </form>
      ) : (
        <ProductSearch onSelect={setProduct} />
      )}

      {done.length > 0 && (
        <section className="done">
          <h2>This round</h2>
          <ul>
            {done.map(({ rec: r, outcome }) => (
              <li key={r.recommendation_id}>
                <span>{r.product_name}</span>
                <span className="muted">
                  {OUTCOME_TEXT[outcome.action]}
                  {outcome.price ? `, ${formatPrice(outcome.price)}` : ""}
                </span>
              </li>
            ))}
          </ul>
          {/* TODO(store): print the round as a sheet for stores that write labels by hand. */}
        </section>
      )}
    </div>
  );
}
