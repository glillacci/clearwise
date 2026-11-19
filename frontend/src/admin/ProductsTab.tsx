import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, errorMessage, formatPrice, type Schemas } from "../api/client";
import { PAGE_SIZE, Pager, TextField, Upload } from "./shared";

type Product = Schemas["ProductOut"];

export default function ProductsTab() {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  // The product being edited, "new" for the empty form, or null when the panel is closed.
  const [editing, setEditing] = useState<Product | "new" | null>(null);

  const products = useQuery({
    queryKey: ["admin", "products", q, page],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/admin/products", {
        params: { query: { q: q || undefined, page, page_size: PAGE_SIZE } },
      });
      if (error) throw error;
      return data;
    },
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["admin"] });

  return (
    <>
      <Upload
        label="Upload a product CSV"
        hint="Columns: id, name, base_price, and optionally unit_cost, barcode and category. Other columns are kept as attributes. Products already stored are overwritten."
        onDone={refresh}
        upload={async (file) => {
          const { data, error } = await api.POST("/api/v1/catalog/products/import", {
            body: { file: file as unknown as string },
            bodySerializer: () => {
              const form = new FormData();
              form.append("file", file);
              return form;
            },
          });
          if (error) throw error;
          return { summary: `${data.created} added, ${data.updated} updated.`, errors: data.errors };
        }}
      />

      <div className="toolbar">
        <label className="field inline">
          <span>Find</span>
          <input
            value={q}
            placeholder="Code, barcode or name"
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
          />
        </label>
        <button type="button" onClick={() => setEditing("new")}>
          Add a product
        </button>
      </div>

      <div className="review-body">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Name</th>
                <th>Category</th>
                <th>Barcode</th>
                <th className="num">Full price</th>
                <th className="num">Unit cost</th>
              </tr>
            </thead>
            <tbody>
              {products.data?.items.map((p) => (
                <tr
                  key={p.id}
                  className={editing !== "new" && editing?.id === p.id ? "selected" : undefined}
                  onClick={() => setEditing(p)}
                  tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && setEditing(p)}
                >
                  <td>{p.id}</td>
                  <td>{p.name}</td>
                  <td>{p.category ?? "–"}</td>
                  <td>{p.barcode ?? "–"}</td>
                  <td className="num">{formatPrice(p.base_price)}</td>
                  <td className="num">{p.unit_cost != null ? formatPrice(p.unit_cost) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {products.data?.total === 0 && (
            <p className="muted pad">{q ? "No products match." : "No products yet. Upload a CSV or add one."}</p>
          )}
          {products.isError && <p className="error pad">{errorMessage(products.error)}</p>}
          <Pager page={page} total={products.data?.total} onPage={setPage} />
        </div>
        {editing && (
          <ProductForm
            key={editing === "new" ? "new" : editing.id}
            product={editing === "new" ? null : editing}
            onClose={() => setEditing(null)}
            onChanged={refresh}
          />
        )}
      </div>
    </>
  );
}

function ProductForm(props: { product: Product | null; onClose: () => void; onChanged: () => void }) {
  const { product } = props;
  const [id, setId] = useState(product?.id ?? "");
  const [name, setName] = useState(product?.name ?? "");
  const [basePrice, setBasePrice] = useState(product?.base_price ?? "");
  const [unitCost, setUnitCost] = useState(product?.unit_cost ?? "");
  const [barcode, setBarcode] = useState(product?.barcode ?? "");
  const [category, setCategory] = useState(product?.category ?? "");
  const [attributes, setAttributes] = useState(JSON.stringify(product?.attributes ?? {}, null, 2));
  const [invalid, setInvalid] = useState<string | null>(null);

  const done = () => {
    props.onChanged();
    props.onClose();
  };

  const save = useMutation({
    onSuccess: done,
    mutationFn: async (parsed: Record<string, unknown>) => {
      const body = {
        name,
        base_price: basePrice,
        unit_cost: unitCost.trim() || null,
        barcode: barcode.trim() || null,
        category: category.trim() || null,
        attributes: parsed,
      };
      const { error } = product
        ? await api.PATCH("/api/v1/admin/products/{product_id}", {
            params: { path: { product_id: product.id } },
            body,
          })
        : await api.POST("/api/v1/admin/products", { body: { id: id.trim(), ...body } });
      if (error) throw error;
    },
  });

  const remove = useMutation({
    onSuccess: done,
    mutationFn: async () => {
      const { error } = await api.DELETE("/api/v1/admin/products/{product_id}", {
        params: { path: { product_id: product!.id } },
      });
      if (error) throw error;
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    let parsed: unknown;
    try {
      parsed = JSON.parse(attributes || "{}");
    } catch {
      parsed = null;
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      setInvalid('Attributes must be a JSON object, for example {"typical_daily_units": 12}.');
      return;
    }
    setInvalid(null);
    save.mutate(parsed as Record<string, unknown>);
  }

  const busy = save.isPending || remove.isPending;
  const failure = invalid ?? (save.isError ? errorMessage(save.error) : remove.isError ? errorMessage(remove.error) : null);

  return (
    <aside className="detail" aria-label={product ? "Edit product" : "Add a product"}>
      <div className="detail-head">
        <h2>{product ? product.name : "Add a product"}</h2>
        <button type="button" className="link" onClick={props.onClose}>
          Close
        </button>
      </div>
      <form className="form" onSubmit={submit}>
        <TextField label="Product code" value={id} onChange={setId} required disabled={product != null} />
        <TextField label="Name" value={name} onChange={setName} required />
        <TextField label="Full price" value={basePrice} onChange={setBasePrice} type="number" step="0.01" required />
        <TextField
          label="Unit cost (what each unit wasted costs; blank for a share of the full price)"
          value={unitCost}
          onChange={setUnitCost}
          type="number"
          step="0.0001"
        />
        <TextField label="Barcode" value={barcode} onChange={setBarcode} />
        <TextField label="Category" value={category} onChange={setCategory} />
        <label className="field">
          <span>Attributes (JSON)</span>
          <textarea rows={5} value={attributes} onChange={(e) => setAttributes(e.target.value)} spellCheck={false} />
        </label>
        {failure && <p className="error">{failure}</p>}
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {save.isPending ? "Saving…" : product ? "Save changes" : "Add product"}
          </button>
          {product && (
            <button
              type="button"
              className="danger"
              disabled={busy}
              onClick={() => window.confirm(`Delete product ${product.id} (${product.name})?`) && remove.mutate()}
            >
              Delete
            </button>
          )}
        </div>
      </form>
    </aside>
  );
}
