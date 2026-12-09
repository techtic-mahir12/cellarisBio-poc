import { Fragment, useEffect, useState } from "react";

import { Finding, Findings, getFindings, reportUrl } from "./api";

const CATEGORIES: Record<string, string> = {
  completeness: "Completeness",
  consistency: "Consistency",
  dimensional: "Dimensional",
  fmea_cp: "PFMEA vs Control Plan",
};

export default function ReviewScreen(props: { id: number; onBack: () => void; onNew: () => void }) {
  const [data, setData] = useState<Findings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [category, setCategory] = useState("all");
  const [priority, setPriority] = useState("all");

  useEffect(() => {
    getFindings(props.id).then(setData).catch((e: Error) => setError(e.message));
  }, [props.id]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Loading...</p>;

  const shown = data.findings.filter(
    (f) => (category === "all" || f.category === category) && (priority === "all" || f.priority === priority),
  );
  const toggle = (id: number) => {
    const next = new Set(open);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setOpen(next);
  };

  return (
    <div className="stack">
      <div className="row between">
        <div>
          <h1>Detailed review</h1>
          <p className="muted">{data.overall_status}</p>
        </div>
        <div className="row">
          {data.synthetic && <span className="badge synthetic">SYNTHETIC DATA</span>}
          <a className="button" href={reportUrl(props.id)} download data-testid="download-report">
            Download Report
          </a>
        </div>
      </div>

      <div className="card row">
        <label className="inline">
          Category
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="all">All</option>
            {Object.entries(CATEGORIES).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label className="inline">
          Priority
          <select value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="all">All</option>
            <option>High</option>
            <option>Medium</option>
            <option>Low</option>
          </select>
        </label>
        <span className="muted">
          {shown.length} of {data.findings.length} findings
        </span>
      </div>

      <div className="card">
        {data.findings.length === 0 ? (
          <p>No issues detected by the automated checks. Engineering judgement is still required.</p>
        ) : (
          <table data-testid="findings-table">
            <thead>
              <tr>
                <th></th>
                <th>Finding</th>
                <th>Category</th>
                <th>Priority</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((f: Finding) => (
                <Fragment key={f.id}>
                  <tr className="clickable" onClick={() => toggle(f.id)} data-testid="finding-row">
                    <td>{open.has(f.id) ? "▾" : "▸"}</td>
                    <td>{f.title}</td>
                    <td>{CATEGORIES[f.category] ?? f.category}</td>
                    <td>
                      <span className={`badge ${f.priority.toLowerCase()}`}>{f.priority}</span>
                    </td>
                  </tr>
                  {open.has(f.id) && (
                    <tr className="detail" data-testid="finding-detail">
                      <td></td>
                      <td colSpan={3}>
                        <p>
                          <strong>Explanation:</strong> {f.explanation}
                        </p>
                        <p>
                          <strong>Recommended action:</strong> {f.action}
                        </p>
                        <table className="evidence">
                          <thead>
                            <tr>
                              <th>Document</th>
                              <th>Page</th>
                              <th>Values</th>
                            </tr>
                          </thead>
                          <tbody>
                            {f.evidence.map((e, i) => (
                              <tr key={i}>
                                <td>{e.document}</td>
                                <td>{e.page ?? "n/a"}</td>
                                <td>
                                  {e.note && <em>{e.note}. </em>}
                                  {Object.entries(e.values)
                                    .map(([k, v]) => `${k}: ${v}`)
                                    .join("; ")}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        <p className="muted">
                          Text written by {f.explanation_source === "llm" ? "the LLM (numbers verified)" : "a template"}.
                        </p>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {data.not_checked.length > 0 && (
        <div className="card">
          <h2>Not checked ({data.not_checked.length})</h2>
          <ul>
            {data.not_checked.map((n, i) => (
              <li key={i}>
                {`${n.characteristic_id ?? ""} ${n.name ?? ""}`.trim()}: {n.reason} ({n.document}
                {n.page != null ? `, page ${n.page}` : ""})
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="row">
        <button className="secondary" onClick={props.onBack}>
          Back to dashboard
        </button>
        <button className="secondary" onClick={props.onNew}>
          New review
        </button>
      </div>
      <p className="muted">AI-assisted review; not a PPAP approval.</p>
    </div>
  );
}
