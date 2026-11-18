import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, errorMessage, formatPrice, type Schemas } from "../api/client";
import { PAGE_SIZE, Pager, TextField, Upload, formatDateTime } from "./shared";

type StockEvent = Schemas["StockEventOut"];
type EventType = StockEvent["event_type"];

const TYPE_TEXT: Record<EventType, string> = {
  stock_add: "Stock added",
  sale: "Sale",
  waste: "Waste at expiry",
  damage: "Damage",
  adjustment: "Adjustment",
  count: "Count",
};
const TYPES = Object.keys(TYPE_TEXT) as EventType[];

export default function StockEventsTab() {
  const queryClient = useQueryClient();
  const [storeId, setStoreId] = useState("");
  const [productId, setProductId] = useState("");
  const [eventType, setEventType] = useState<EventType | "">("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<StockEvent | null>(null);

  const filters = {
    store_id: storeId || undefined,
    product_id: productId || undefined,
    event_type: eventType || undefined,
  };

  const events = useQuery({
    queryKey: ["admin", "stock-events", filters, page],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/admin/stock-events", {
        params: { query: { ...filters, page, page_size: PAGE_SIZE } },
      });
      if (error) throw error;
      return data;
    },
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["admin"] });
  const filter = (set: (value: string) => void) => (value: string) => {
    set(value.trim());
    setPage(1);
  };

  return (
    <>
      <Upload
        label="Upload a stock event CSV"
        hint="Columns: id, store_id, product_id, expiry_date, event_type, quantity, full_price, occurred_at, and optionally reduced_price. Events whose id is already stored are skipped, not overwritten."
        onDone={refresh}
        upload={async (file) => {
          const { data, error } = await api.POST("/api/v1/stock/events/import", {
            body: { file: file as unknown as string },
            bodySerializer: () => {
              const form = new FormData();
              form.append("file", file);
              return form;
            },
          });
          if (error) throw error;
          return {
            summary: `${data.created} added, ${data.duplicates} already stored and skipped.`,
            errors: data.errors,
          };
        }}
      />

      <div className="filters">
        <label className="field inline">
          <span>Store</span>
          <input value={storeId} placeholder="All stores" onChange={(e) => filter(setStoreId)(e.target.value)} />
        </label>
        <label className="field inline">
          <span>Product code</span>
          <input value={productId} placeholder="All products" onChange={(e) => filter(setProductId)(e.target.value)} />
        </label>
        <label className="field inline">
          <span>Type</span>
          <select
            value={eventType}
            onChange={(e) => {
              setEventType(e.target.value as EventType | "");
              setPage(1);
            }}
          >
            <option value="">Any</option>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {TYPE_TEXT[t]}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="review-body">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Store</th>
                <th>Product</th>
                <th>Expiry</th>
                <th>Type</th>
                <th className="num">Quantity</th>
                <th className="num">Full price</th>
                <th className="num">Reduced</th>
                <th>Event id</th>
              </tr>
            </thead>
            <tbody>
              {events.data?.items.map((ev) => (
                <tr
                  key={ev.id}
                  className={editing?.id === ev.id ? "selected" : undefined}
                  onClick={() => setEditing(ev)}
                  tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && setEditing(ev)}
                >
                  <td>{formatDateTime(ev.occurred_at)}</td>
                  <td>{ev.store_id}</td>
                  <td>{ev.product_id}</td>
                  <td>{ev.expiry_date}</td>
                  <td>{TYPE_TEXT[ev.event_type]}</td>
                  <td className="num">{ev.quantity > 0 ? `+${ev.quantity}` : ev.quantity}</td>
                  <td className="num">{formatPrice(ev.full_price)}</td>
                  <td className="num">{ev.reduced_price == null ? "–" : formatPrice(ev.reduced_price)}</td>
                  <td>{ev.id}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {events.data?.total === 0 && <p className="muted pad">No stock events match.</p>}
          {events.isError && <p className="error pad">{errorMessage(events.error)}</p>}
          <Pager page={page} total={events.data?.total} onPage={setPage} />
        </div>
        {editing && (
          <StockEventForm key={editing.id} event={editing} onClose={() => setEditing(null)} onChanged={refresh} />
        )}
      </div>
    </>
  );
}

function StockEventForm(props: { event: StockEvent; onClose: () => void; onChanged: () => void }) {
  const { event } = props;
  const [storeId, setStoreId] = useState(event.store_id);
  const [productId, setProductId] = useState(event.product_id);
  const [expiryDate, setExpiryDate] = useState(event.expiry_date);
  const [eventType, setEventType] = useState<EventType>(event.event_type);
  const [quantity, setQuantity] = useState(String(event.quantity));
  const [fullPrice, setFullPrice] = useState(event.full_price);
  const [reducedPrice, setReducedPrice] = useState(event.reduced_price ?? "");
  const [occurredAt, setOccurredAt] = useState(event.occurred_at);

  const done = () => {
    props.onChanged();
    props.onClose();
  };
  const path = { event_id: event.id };

  const save = useMutation({
    onSuccess: done,
    mutationFn: async () => {
      const { error } = await api.PATCH("/api/v1/admin/stock-events/{event_id}", {
        params: { path },
        body: {
          store_id: storeId.trim(),
          product_id: productId.trim(),
          expiry_date: expiryDate,
          event_type: eventType,
          quantity: Number(quantity),
          full_price: fullPrice,
          reduced_price: reducedPrice === "" ? null : reducedPrice,
          occurred_at: occurredAt.trim(),
        },
      });
      if (error) throw error;
    },
  });

  const remove = useMutation({
    onSuccess: done,
    mutationFn: async () => {
      const { error } = await api.DELETE("/api/v1/admin/stock-events/{event_id}", { params: { path } });
      if (error) throw error;
    },
  });

  const busy = save.isPending || remove.isPending;
  const failure = save.isError ? errorMessage(save.error) : remove.isError ? errorMessage(remove.error) : null;

  return (
    <aside className="detail" aria-label="Edit stock event">
      <div className="detail-head">
        <h2>Event {event.id}</h2>
        <button type="button" className="link" onClick={props.onClose}>
          Close
        </button>
      </div>
      <p className="muted">Imported {formatDateTime(event.ingested_at)}. Changes are kept in the change history.</p>
      <form
        className="form"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <TextField label="Store" value={storeId} onChange={setStoreId} required />
        <TextField label="Product code" value={productId} onChange={setProductId} required />
        <TextField label="Expiry date" value={expiryDate} onChange={setExpiryDate} type="date" required />
        <label className="field">
          <span>Type</span>
          <select value={eventType} onChange={(e) => setEventType(e.target.value as EventType)}>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {TYPE_TEXT[t]}
              </option>
            ))}
          </select>
        </label>
        <TextField
          label="Quantity (negative for sales, waste and damage)"
          value={quantity}
          onChange={setQuantity}
          type="number"
          step="1"
          required
        />
        <TextField label="Full price, per unit" value={fullPrice} onChange={setFullPrice} type="number" step="0.01" required />
        <TextField label="Reduced price, if any" value={reducedPrice} onChange={setReducedPrice} type="number" step="0.01" />
        <TextField
          label="Happened at (with UTC offset)"
          value={occurredAt}
          onChange={setOccurredAt}
          placeholder="2026-11-13T14:05:00Z"
          required
        />
        {failure && <p className="error">{failure}</p>}
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {save.isPending ? "Saving…" : "Save changes"}
          </button>
          <button
            type="button"
            className="danger"
            disabled={busy}
            onClick={() => window.confirm(`Delete stock event ${event.id}? Stock on hand will change.`) && remove.mutate()}
          >
            Delete
          </button>
        </div>
      </form>
    </aside>
  );
}
