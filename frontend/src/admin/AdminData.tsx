import { useState } from "react";

import AuditTab from "./AuditTab";
import ProductsTab from "./ProductsTab";
import StockEventsTab from "./StockEventsTab";

const TABS = [
  { id: "products", label: "Products", Panel: ProductsTab },
  { id: "stock", label: "Stock events", Panel: StockEventsTab },
  { id: "audit", label: "Change history", Panel: AuditTab },
] as const;

/** Data management for administrators: upload, browse, correct and delete (ADR-0017). */
export default function AdminData() {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("products");
  const { Panel } = TABS.find((t) => t.id === tab)!;
  return (
    <div className="review">
      <div className="tabs" role="tablist" aria-label="Data">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={t.id === tab} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      <Panel />
    </div>
  );
}
