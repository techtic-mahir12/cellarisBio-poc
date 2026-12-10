import { useEffect, useState } from "react";

import { ConferenceUploadResult, getWorkflowStatus, runCycle, runWorkflow, uploadConference, WorkflowRun } from "../api";
import { Chip, dt, Json, Page, StatusChip } from "../ui";

const WORKFLOWS: { name: string; label: string; desc: string }[] = [
  { name: "W1", label: "W1 Apollo + Instantly", desc: "Outbound sequences, enrolment by bucket." },
  { name: "W2", label: "W2 SES newsletter", desc: "Click-based follow-up enrolment." },
  { name: "W3", label: "W3 Zoom webinar", desc: "Attendee, no-show and Q&A follow-up." },
  { name: "W4", label: "W4 Conference leads", desc: "Conference list import and reactivation drafts." },
  { name: "W5", label: "W5 Chatbot leads", desc: "Qualified leads, escalation tasks." },
];

interface RunState {
  loading: boolean;
  result?: WorkflowRun | Record<string, unknown>;
  error?: string;
  at?: string;
}

export default function Workflows() {
  const [runs, setRuns] = useState<Record<string, RunState>>({});
  const [uploads, setUploads] = useState<{ name: string; res?: ConferenceUploadResult; error?: string }[]>([]);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    getWorkflowStatus()
      .then((st) =>
        setRuns((r) => {
          const seeded: Record<string, RunState> = {};
          Object.entries(st).forEach(([k, v]) => (seeded[k] = { loading: false, result: v, at: v.ran_at ?? undefined }));
          return { ...seeded, ...r };
        }),
      )
      .catch(() => undefined); // the cards simply stay on "never run"
  }, []);

  const run = async (key: string, fn: () => Promise<WorkflowRun | Record<string, unknown>>) => {
    setRuns((r) => ({ ...r, [key]: { ...r[key], loading: true, error: undefined } }));
    try {
      const result = await fn();
      setRuns((r) => ({ ...r, [key]: { loading: false, result, at: new Date().toISOString() } }));
    } catch (e) {
      setRuns((r) => ({ ...r, [key]: { loading: false, error: (e as Error).message, at: new Date().toISOString() } }));
    }
  };

  const onFiles = async (files: FileList | null) => {
    if (!files) return;
    setUploading(true);
    for (const f of Array.from(files)) {
      try {
        const res = await uploadConference(f);
        setUploads((u) => [{ name: f.name, res }, ...u]);
      } catch (e) {
        setUploads((u) => [{ name: f.name, error: (e as Error).message }, ...u]);
      }
    }
    setUploading(false);
  };

  const card = (key: string, title: string, desc: string, fn: () => Promise<WorkflowRun | Record<string, unknown>>, primary = false) => {
    const s = runs[key];
    const res = s?.result as Record<string, unknown> | undefined;
    const created = res ? (res.actions_created ?? res.actions ?? res.proposed) : undefined;
    return (
      <div className="card" key={key}>
        <div className="row">
          <h3>{title}</h3>
          <span className="spacer" />
          {s?.error ? <StatusChip status="error" /> : s?.result ? <StatusChip status={String(res?.status ?? "ok")} /> : <Chip>never run</Chip>}
        </div>
        <p className="muted small">{desc}</p>
        <button className={`btn ${primary ? "primary" : ""}`} disabled={s?.loading} onClick={() => run(key, fn)}>
          {s?.loading ? "Running…" : `Run ${key === "cycle" ? "cycle" : key}`}
        </button>
        {s?.at && <div className="muted small">Last run {dt(s.at)}</div>}
        {s?.error && <div className="inline-error">{s.error}</div>}
        {res && (
          <>
            {created !== undefined && (
              <div className="small">
                Actions created: <strong>{typeof created === "object" ? JSON.stringify(created) : String(created)}</strong>
              </div>
            )}
            <details>
              <summary className="small">Result detail</summary>
              <Json value={res} />
            </details>
          </>
        )}
      </div>
    );
  };

  return (
    <Page title="Workflows" sub="Run cycle loads the data and works out stages, tiers and next actions. Each workflow adds its own actions. Everything it proposes waits in the approval queue.">
      <div className="grid3">
        {card("cycle", "Run cycle", "Ingest, merge, suppress, score, stage, route and propose actions.", runCycle, true)}
        {WORKFLOWS.map((w) => card(w.name, w.label, w.desc, () => runWorkflow(w.name)))}
      </div>
      <h2>Conference images</h2>
      <div className="card">
        <p className="muted small">Upload badge or business-card photos. Extraction needs a vision LLM; without one the API says so and nothing is invented.</p>
        <input type="file" accept="image/*" multiple disabled={uploading} onChange={(e) => onFiles(e.target.files)} />
        {uploading && <div className="muted small">Uploading…</div>}
        {uploads.length === 0 && !uploading && <div className="muted small">No uploads yet.</div>}
        {uploads.map((u, i) => (
          <div className="upload" key={i}>
            <strong>{u.name}</strong>
            {u.error && <div className="inline-error">{u.error}</div>}
            {u.res?.needs_vision_llm && <div className="notice amber">{u.res.message ?? "This needs a vision LLM, which is not configured."}</div>}
            {u.res && !u.res.needs_vision_llm && (
              <table className="plain">
                <tbody>
                  {Object.entries(u.res.extracted ?? {}).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>{String(v)}</td>
                      <td>{u.res?.confidence?.[k] !== undefined ? `${Math.round((u.res.confidence[k] ?? 0) * 100)}%` : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        ))}
      </div>
    </Page>
  );
}
