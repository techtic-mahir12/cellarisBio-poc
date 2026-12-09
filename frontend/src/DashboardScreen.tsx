import { useEffect, useState } from "react";

import { DOC_TYPE_LABELS, getReview, Review } from "./api";

const CATEGORY_TILES: [string, string, string][] = [
  ["consistency", "Cross-document inconsistencies", "Part number, revision, material or special characteristics differ"],
  ["dimensional", "Dimensional non-conformities", "Measured values outside drawing tolerance or not measured"],
  ["fmea_cp", "PFMEA vs Control Plan gaps", "Failure modes without a control, or weak controls"],
  ["completeness", "Completeness / manual review", "Missing documents or files the tool could not read"],
];

function docStatus(status: string, message: string): [string, string] {
  if (status === "ok") return ["Processed", "ok"];
  if (status === "no_text_extracted") return ["Not readable (scan?): manual review", "warn"];
  if (status === "error") return [`Error: ${message || "could not be processed"}`, "bad"];
  if (status === "processing") return ["Reading...", "busy"];
  return ["Waiting", "idle"];
}

export default function DashboardScreen(props: { id: number; onDetails: (category?: string) => void; onNew: () => void }) {
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stop = false;
    async function poll() {
      try {
        const r = await getReview(props.id);
        if (stop) return;
        setReview(r);
        if (r.status === "processing") setTimeout(poll, 1000);
      } catch (e) {
        if (!stop) setError((e as Error).message);
      }
    }
    poll();
    return () => {
      stop = true;
    };
  }, [props.id]);

  if (error) return <p className="error">{error}</p>;
  if (!review) return <p className="muted">Loading...</p>;
  const s = review.summary;
  const done = review.status === "done";
  const failed = review.status === "error";
  const docs = review.documents;
  const finished = docs.filter((d) => ["ok", "no_text_extracted", "error"].includes(d.status)).length;
  const present = new Set(Object.keys(s.by_type ?? {}));
  const manual = docs.filter((d) => d.status === "no_text_extracted" || d.status === "error");
  const clean = s.overall_status === "No issues detected";
  const high = s.by_priority?.High ?? 0;
  const common = (vals: (string | null)[]) => {
    const n: Record<string, number> = {};
    vals.forEach((v) => v && (n[v] = (n[v] ?? 0) + 1));
    return Object.entries(n).sort((a, b) => b[1] - a[1])[0]?.[0];
  };
  const usualPart = common(docs.map((d) => d.part_number));
  const usualRev = common(docs.map((d) => d.revision));
  const odd = (v: string | null, usual?: string) => (done && v && usual && v !== usual ? "odd" : "");

  return (
    <div className="stack">
      <div className="row between">
        <div>
          <h1>Review summary</h1>
          <p className="muted">
            <strong>{review.supplier_name || "Supplier not entered"}</strong> · Part {review.part_number || "not entered"}
            {review.project_reference ? ` · ${review.project_reference}` : ""} · Review #{review.id}
          </p>
        </div>
        {review.synthetic && (
          <span className="badge synthetic" data-testid="synthetic">
            SYNTHETIC DATA
          </span>
        )}
      </div>

      {!done && !failed && (
        <div className="card banner busy" data-testid="processing">
          <div className="spinner" />
          <div className="grow">
            <strong>Reading and checking documents... {finished} of {docs.length} done</strong>
            <div className="progress">
              <div style={{ width: `${docs.length ? (finished / docs.length) * 100 : 0}%` }} />
            </div>
            <span className="muted small">Usually 30-60 seconds. This page updates by itself.</span>
          </div>
        </div>
      )}
      {failed && (
        <div className="card banner bad">
          <strong>The review could not be completed.</strong> Check that the backend and database are running, then
          start a new review.
        </div>
      )}
      {done && (
        <div className={`card banner ${clean ? "ok" : "review"}`}>
          <div className="banner-icon">{clean ? "✓" : "!"}</div>
          <div className="grow">
            <p className="status" data-testid="overall">
              {s.overall_status}
            </p>
            <span>
              {clean
                ? "The automated checks found no issues. An engineer still makes the final decision."
                : `${s.total ?? 0} finding(s) to look at${high ? `, ${high} of them High priority` : ""}. ` +
                  "Open the findings to see the evidence and the recommended action."}
            </span>
          </div>
          {!clean && (
            <button className="primary" onClick={() => props.onDetails()}>
              View findings
            </button>
          )}
        </div>
      )}

      {done && (
        <div className="grid">
          {CATEGORY_TILES.map(([key, label, hint]) => {
            const n = s.by_category?.[key] ?? 0;
            return (
              <button
                key={key}
                className={`card tile${n ? " has" : ""}`}
                onClick={() => props.onDetails(key)}
                disabled={!n}
                title={n ? "Show these findings" : "Nothing found"}
              >
                <span className="big" data-testid={`count-${key}`}>
                  {n}
                </span>
                <span className="tile-label">{label}</span>
                <span className="muted small">{hint}</span>
              </button>
            );
          })}
        </div>
      )}

      <div className="two-col">
        <div className="card">
          <h2>Documents ({docs.length})</h2>
          <table className="docs">
            <thead>
              <tr>
                <th>File</th>
                <th>Recognised as</th>
                <th>Part / Rev.</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {docs.map((d) => {
                const [label, tone] = docStatus(d.status, d.status_message);
                return (
                  <tr key={d.id} className={tone === "warn" || tone === "bad" ? "warn-row" : ""}>
                    <td className="fname">{d.filename}</td>
                    <td>
                      {d.doc_type ? DOC_TYPE_LABELS[d.doc_type] : <span className="muted">-</span>}
                      {d.classification_confidence != null && (
                        <span className="muted small"> · {d.classification_confidence}% sure</span>
                      )}
                    </td>
                    <td>
                      <span className={odd(d.part_number, usualPart)}>{d.part_number ?? "-"}</span> /{" "}
                      <span className={odd(d.revision, usualRev)}>{d.revision ?? "-"}</span>
                    </td>
                    <td data-testid="doc-status">
                      <span className={`state ${tone}`}>{label}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {manual.length > 0 && (
            <p className="error" data-testid="manual-review">
              {manual.length} document(s) need manual review: {manual.map((d) => d.filename).join(", ")}
            </p>
          )}
        </div>

        {done && (
          <div className="card">
            <h2>Required documents</h2>
            <ul className="checklist">
              {(s.required_documents ?? []).map((t) => (
                <li key={t} className={present.has(t) ? "ok" : "missing"}>
                  <span className="mark">{present.has(t) ? "✓" : "✗"}</span>
                  {DOC_TYPE_LABELS[t] ?? t}
                  {!present.has(t) && <span className="small"> (missing)</span>}
                </li>
              ))}
            </ul>
            <p className="muted small">Required list is pending JG confirmation (config/rules.yaml).</p>
          </div>
        )}
      </div>

      {done && (s.not_checked?.length ?? 0) > 0 && (
        <details className="card">
          <summary>
            <strong>Not checked automatically ({s.not_checked!.length})</strong>
            <span className="muted"> · these need an engineer's check; they are not counted as passed</span>
          </summary>
          <table data-testid="not-checked">
            <thead>
              <tr>
                <th>Characteristic</th>
                <th>Reason</th>
                <th>Where</th>
              </tr>
            </thead>
            <tbody>
              {s.not_checked!.map((n, i) => (
                <tr key={i}>
                  <td>{`${n.characteristic_id ?? ""} ${n.name ?? ""}`.trim()}</td>
                  <td>{n.reason}</td>
                  <td>
                    {n.document}
                    {n.page != null ? `, page ${n.page}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}

      <div className="row">
        <button className="primary" onClick={() => props.onDetails()} disabled={!done}>
          {done ? `View detailed review (${s.total ?? 0} findings)` : "Findings available when processing ends"}
        </button>
        <button className="secondary" onClick={props.onNew}>
          New review
        </button>
      </div>
    </div>
  );
}
