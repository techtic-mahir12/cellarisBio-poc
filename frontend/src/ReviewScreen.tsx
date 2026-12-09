import { useEffect, useState } from "react";

import { Finding, Findings, getFindings, reportUrl } from "./api";

const CATEGORIES: Record<string, string> = {
  consistency: "Consistency",
  dimensional: "Dimensional",
  fmea_cp: "PFMEA vs Control Plan",
  completeness: "Completeness",
};

const PRIORITY_HELP: Record<string, string> = {
  High: "Likely affects fit, function or safety; look at it first",
  Medium: "Needs an engineer's check",
  Low: "Minor or documentation issue",
};

function label(key: string): string {
  return key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function FindingCard({ f, open, onToggle }: { f: Finding; open: boolean; onToggle: () => void }) {
  return (
    <div className={`finding p-${f.priority.toLowerCase()}${open ? " open" : ""}`}>
      <button className="finding-head" onClick={onToggle} data-testid="finding-row" aria-expanded={open}>
        <span className={`badge ${f.priority.toLowerCase()}`}>{f.priority}</span>
        <span className="finding-title">{f.title}</span>
        <span className="cat">{CATEGORIES[f.category] ?? f.category}</span>
        <span className="chev">{open ? "▾" : "▸"}</span>
      </button>
      {open && (
        <div className="finding-body" data-testid="finding-detail">
          <div className="explain">
            <div>
              <h3>What was found</h3>
              <p>{f.explanation}</p>
            </div>
            <div className="action">
              <h3>Recommended action</h3>
              <p>{f.action}</p>
            </div>
          </div>
          <h3>Evidence</h3>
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
                  <td className="fname">{e.document}</td>
                  <td>{e.page ?? "-"}</td>
                  <td>
                    {e.note && <div className="muted">{e.note}</div>}
                    {Object.entries(e.values).map(([k, v]) => (
                      <span className="kv" key={k}>
                        {label(k)}: <strong>{v}</strong>
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">
            {f.explanation_source === "llm"
              ? "Explanation written by AI from the rule result; every number was checked against the documents."
              : "Explanation generated from a fixed template."}
          </p>
        </div>
      )}
    </div>
  );
}

export default function ReviewScreen(props: {
  id: number;
  initialCategory?: string;
  onBack: () => void;
  onNew: () => void;
}) {
  const [data, setData] = useState<Findings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [category, setCategory] = useState(props.initialCategory ?? "all");
  const [priority, setPriority] = useState("all");

  useEffect(() => {
    getFindings(props.id).then(setData).catch((e: Error) => setError(e.message));
  }, [props.id]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading...</p>;

  const shown = data.findings.filter(
    (f) => (category === "all" || f.category === category) && (priority === "all" || f.priority === priority),
  );
  const count = (p: string) => data.findings.filter((f) => f.priority === p).length;
  const toggle = (id: number) => {
    const next = new Set(open);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setOpen(next);
  };
  const allOpen = shown.length > 0 && shown.every((f) => open.has(f.id));

  return (
    <div className="stack">
      <div className="row between">
        <div>
          <h1>Findings</h1>
          <p className="muted">
            {data.overall_status} · Review #{data.review_id}
          </p>
        </div>
        <div className="row">
          {data.synthetic && <span className="badge synthetic">SYNTHETIC DATA</span>}
          <a className="button primary" href={reportUrl(props.id)} download data-testid="download-report">
            ⬇ Download Report (PDF)
          </a>
        </div>
      </div>

      {data.findings.length > 0 && (
        <div className="prio-row">
          {(["High", "Medium", "Low"] as const).map((p) => (
            <button
              key={p}
              className={`prio-chip ${p.toLowerCase()}${priority === p ? " active" : ""}`}
              onClick={() => setPriority(priority === p ? "all" : p)}
              title={PRIORITY_HELP[p]}
            >
              <span className="n">{count(p)}</span>
              <span>
                <strong>{p}</strong>
                <span className="small">{PRIORITY_HELP[p]}</span>
              </span>
            </button>
          ))}
        </div>
      )}

      {data.findings.length > 0 && (
        <div className="card row filters">
          <label className="inline">
            Category
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="all">All categories</option>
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
              <option value="all">All priorities</option>
              <option>High</option>
              <option>Medium</option>
              <option>Low</option>
            </select>
          </label>
          <span className="muted grow">
            Showing {shown.length} of {data.findings.length}. Click a finding to see the evidence.
          </span>
          {(category !== "all" || priority !== "all") && (
            <button className="link" onClick={() => (setCategory("all"), setPriority("all"))}>
              Clear filters
            </button>
          )}
          <button className="link" onClick={() => setOpen(allOpen ? new Set() : new Set(shown.map((f) => f.id)))}>
            {allOpen ? "Collapse all" : "Expand all"}
          </button>
        </div>
      )}

      {data.findings.length === 0 ? (
        <div className="card banner ok">
          <div className="banner-icon">✓</div>
          <div>
            <strong>No issues detected by the automated checks.</strong>
            <div>Engineering judgement is still required before any PPAP decision.</div>
          </div>
        </div>
      ) : (
        <div className="findings" data-testid="findings-table">
          {shown.map((f) => (
            <FindingCard key={f.id} f={f} open={open.has(f.id)} onToggle={() => toggle(f.id)} />
          ))}
          {shown.length === 0 && <p className="muted">No findings match these filters.</p>}
        </div>
      )}

      {data.not_checked.length > 0 && (
        <details className="card">
          <summary>
            <strong>Not checked automatically ({data.not_checked.length})</strong>
            <span className="muted"> · need an engineer's check; not counted as passed</span>
          </summary>
          <ul>
            {data.not_checked.map((n, i) => (
              <li key={i}>
                <strong>{`${n.characteristic_id ?? ""} ${n.name ?? ""}`.trim()}</strong>: {n.reason}{" "}
                <span className="muted">
                  ({n.document}
                  {n.page != null ? `, page ${n.page}` : ""})
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      <div className="row">
        <button className="secondary" onClick={props.onBack}>
          ← Back to summary
        </button>
        <button className="secondary" onClick={props.onNew}>
          New review
        </button>
      </div>
      <p className="muted small">AI-assisted review; not a PPAP approval. The final decision is made by an engineer.</p>
    </div>
  );
}
