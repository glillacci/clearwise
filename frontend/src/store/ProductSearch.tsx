import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, formatPrice, type Schemas } from "../api/client";
import { DEMO } from "../api/devUser";

type Product = Schemas["ProductOut"];

// Works with typing, and with USB or Bluetooth barcode scanners, which type the code and
// press Enter. TODO(store): camera scanning on phones and tablets (BarcodeDetector API,
// with a library such as ZXing where it's unsupported).
export default function ProductSearch({ onSelect }: { onSelect: (p: Product) => void }) {
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const results = useQuery({
    queryKey: ["products", query],
    // Demo visitors don't know the catalog, so they get a list to pick from.
    enabled: DEMO || query.length > 0,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/catalog/products", {
        params: { query: { q: query } },
      });
      if (error) throw error;
      return data;
    },
  });

  const choose = (p: Product) => {
    setText("");
    setQuery("");
    onSelect(p);
  };

  return (
    <div className="search">
      <label className="field">
        <span>Find a product</span>
        <input
          type="search"
          inputMode="search"
          autoFocus
          placeholder="Scan a barcode or type a name"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={async (e) => {
            if (e.key !== "Enter" || !text.trim()) return;
            const { data } = await api.GET("/api/v1/catalog/products", {
              params: { query: { q: text.trim() } },
            });
            if (data?.length === 1) choose(data[0]);
            else setQuery(text.trim());
          }}
        />
      </label>
      {query && results.data?.length === 0 && (
        <p className="muted">No products match “{query}”. Check the code or try part of the name.</p>
      )}
      {results.data && results.data.length > 0 && (
        <ul className="results">
          {results.data.map((p) => (
            <li key={p.id}>
              <button type="button" onClick={() => choose(p)}>
                <span>{p.name}</span>
                <span className="muted">{formatPrice(p.base_price)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
