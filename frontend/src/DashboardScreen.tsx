import { useEffect, useState } from "react";

import { DOC_TYPE_LABELS, getReview, Review } from "./api";

const CATEGORY_LABELS: [string, string][] = [
  ["completeness", "Completeness / manual review"],
  ["consistency", "Cross-document inconsistencies"],
  ["dimensional", "Dimensional (drawing vs inspection)"],
  ["fmea_cp", "PFMEA vs Control Plan gaps"],
];

function docStatus(status: string, message: string): string {
  if (status === "ok") return "Processed";
  if (status === "no_text_extracted") return "No text extracted: manual review required";
  if (status === "error") return `Error: ${message || "could not be processed"}`;
  return "Processing...";
}

export default function DashboardScreen(props: { id: number; onDetails: () => void; onNew: () => void }) {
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
  if (!review) return <p>Loading...</p>;
  const s = review.summary;
  const done = review.status === "done";
  const present = new Set(Object.keys(s.by_type ?? {}));
  const manual = review.documents.filter((d) => d.status === "no_text_extracted" || d.status === "error");

  return (
    <div className="stack">
      <div className="row between">
        <div>
          <h1>Review dashboard</h1>
          <p className="muted">
            {review.supplier_name || "Supplier not entered"} · {review.part_number || "part number not entered"}
            {review.project_reference ? ` · ${review.project_reference}` : ""}
          </p>
        </div>
        {review.synthetic && (
          <span className="badge synthetic" data-testid="synthetic">
            SYNTHETIC DATA
          </span>
        )}
      </div>

      <div className="card">
        <h2>Overall status</h2>
        {!done && <p data-testid="processing">Processing documents...</p>}
        {done && (
          <p className={s.overall_status === "No issues detected" ? "status ok" : "status review"} data-testid="overall">
            {s.overall_status}
          </p>
        )}
        <p className="muted">This tool never approves or rejects a PPAP. Engineers decide.</p>
      </div>

      {done && (
        <div className="grid">
          {CATEGORY_LABELS.map(([key, label]) => (
            <div className="card tile" key={key}>
              <div className="big" data-testid={`count-${key}`}>
                {s.by_category?.[key] ?? 0}
              </div>
              <div>{label}</div>
            </div>
          ))}
        </div>
      )}

      <div className="card">
        <h2>Documents</h2>
        <table>
          <thead>
            <tr>
              <th>File</th>
              <th>Classified as</th>
              <th>Confidence</th>
              <th>Part no. / Rev.</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {review.documents.map((d) => (
              <tr key={d.id} className={d.status === "ok" ? "" : "warn-row"}>
                <td>{d.filename}</td>
                <td>{d.doc_type ? DOC_TYPE_LABELS[d.doc_type] : "Not classified"}</td>
                <td>{d.classification_confidence != null ? `${d.classification_confidence}%` : "-"}</td>
                <td>
                  {d.part_number ?? "-"} / {d.revision ?? "-"}
                </td>
                <td data-testid="doc-status">{docStatus(d.status, d.status_message)}</td>
              </tr>
            ))}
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
          <h2>Document completeness</h2>
          <p className="muted">Required types come from config/rules.yaml (pending JG confirmation).</p>
          <ul className="checklist">
            {(s.required_documents ?? []).map((t) => (
              <li key={t} className={present.has(t) ? "ok" : "missing"}>
                {present.has(t) ? "Present" : "Missing"}: {DOC_TYPE_LABELS[t] ?? t}
              </li>
            ))}
          </ul>
        </div>
      )}

      {done && (s.not_checked?.length ?? 0) > 0 && (
        <div className="card">
          <h2>Not checked ({s.not_checked!.length})</h2>
          <p className="muted">These characteristics were not verified. They are not counted as passed.</p>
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
        </div>
      )}

      <div className="row">
        <button onClick={props.onDetails} disabled={!done}>
          View detailed review ({s.total ?? 0} findings)
        </button>
        <button className="secondary" onClick={props.onNew}>
          New review
        </button>
      </div>
    </div>
  );
}
