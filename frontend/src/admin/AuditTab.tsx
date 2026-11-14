import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage, type Schemas } from "../api/client";
import { PAGE_SIZE, Pager, formatDateTime } from "./shared";

type Entry = Schemas["AuditEntryOut"];

const TABLE_TEXT: Record<Entry["table_name"], string> = { products: "Product", stock_events: "Stock event" };
const ACTION_TEXT: Record<Entry["action"], string> = {
  create: "Added",
  update: "Changed",
  delete: "Deleted",
  import: "Uploaded a file",
};

const show = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value));

/** What an entry did, one line per field: only the fields that differ for a change. */
function describe(entry: Entry): string {
  const before = entry.before ?? {};
  const after = entry.after ?? {};
  if (entry.action === "update") {
    return Object.keys(after)
      .filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]))
      .map((k) => `${k}: ${show(before[k])} → ${show(after[k])}`)
      .join("\n");
  }
  return Object.entries(entry.action === "delete" ? before : after)
    .map(([k, v]) => `${k}: ${show(v)}`)
    .join("\n");
}

/** Read-only log of every upload, correction and deletion made by an administrator. */
export default function AuditTab() {
  const [page, setPage] = useState(1);
  const entries = useQuery({
    queryKey: ["admin", "audit", page],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/admin/audit", {
        params: { query: { page, page_size: PAGE_SIZE } },
      });
      if (error) throw error;
      return data;
    },
  });

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Who</th>
            <th>What</th>
            <th>Row</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {entries.data?.items.map((entry) => (
            <tr key={entry.id} style={{ cursor: "default" }}>
              <td>{formatDateTime(entry.created_at)}</td>
              <td>{entry.user_id}</td>
              <td>
                {TABLE_TEXT[entry.table_name]}: {ACTION_TEXT[entry.action].toLowerCase()}
              </td>
              <td>{entry.row_id ?? "–"}</td>
              <td>
                <pre className="change">{describe(entry)}</pre>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {entries.data?.total === 0 && <p className="muted pad">No changes have been made yet.</p>}
      {entries.isError && <p className="error pad">{errorMessage(entries.error)}</p>}
      <Pager page={page} total={entries.data?.total} onPage={setPage} />
    </div>
  );
}
