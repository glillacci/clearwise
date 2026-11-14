import { useState, type FormEvent } from "react";

import { errorMessage } from "../api/client";

export const PAGE_SIZE = 25;

export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "short", timeStyle: "short" });

export function Pager(props: { page: number; total: number | undefined; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil((props.total ?? 0) / PAGE_SIZE));
  return (
    <div className="pager">
      <button type="button" disabled={props.page <= 1} onClick={() => props.onPage(props.page - 1)}>
        Previous
      </button>
      <span className="muted">
        Page {props.page} of {pages}
        {props.total != null && `, ${props.total} in total`}
      </span>
      <button type="button" disabled={props.page >= pages} onClick={() => props.onPage(props.page + 1)}>
        Next
      </button>
    </div>
  );
}

export type UploadOutcome = { summary: string; errors: string[] };

/** A CSV upload row. `upload` sends the file and describes the result; it throws the API error. */
export function Upload(props: {
  label: string;
  hint: string;
  upload: (file: File) => Promise<UploadOutcome>;
  onDone: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<UploadOutcome | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!file) return;
    const form = e.currentTarget;
    setBusy(true);
    setOutcome(null);
    setFailure(null);
    try {
      setOutcome(await props.upload(file));
      props.onDone();
      form.reset();
      setFile(null);
    } catch (error) {
      setFailure(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="upload" onSubmit={submit}>
      <label className="field">
        <span>{props.label}</span>
        <div className="upload-row">
          <input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <button type="submit" disabled={!file || busy}>
            {busy ? "Uploading…" : "Upload"}
          </button>
        </div>
      </label>
      <p className="muted">{props.hint}</p>
      {failure && <p className="error">{failure}</p>}
      {outcome && <p role="status">{outcome.summary}</p>}
      {outcome && outcome.errors.length > 0 && (
        <ul className="error">
          {outcome.errors.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
    </form>
  );
}

export function TextField(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  required?: boolean;
  disabled?: boolean;
  placeholder?: string;
  step?: string;
}) {
  const { label, onChange, ...input } = props;
  return (
    <label className="field">
      <span>{label}</span>
      <input {...input} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}
