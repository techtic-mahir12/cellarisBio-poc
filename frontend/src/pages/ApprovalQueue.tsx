import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import {
  ActionItem,
  approveAction,
  editAction,
  Evidence,
  getActions,
  getReviewSettings,
  rejectAction,
  setTier2Review,
} from "../api";
import { Chip, Page, State, StatusChip, TierChip, useLoad } from "../ui";

function evidenceText(e: Evidence | string): string {
  if (typeof e === "string") return e;
  const r = e as Record<string, unknown>;
  if (e.quote || e.text) return `${e.message_id ? `[${e.message_id}] ` : ""}${e.quote ?? e.text}`;
  if (Array.isArray(r.transcript)) {
    const lead = r.lead && typeof r.lead === "object" ? ` Lead: ${JSON.stringify(r.lead)}.` : "";
    return `Chat transcript.${lead}\n${(r.transcript as string[]).join("\n")}`;
  }
  return Object.entries(r)
    .filter(([, v]) => v !== null && v !== "")
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

const ACTION_LABEL: Record<string, string> = {
  draft: "Outlook draft",
  enrol: "Enrol in sequence",
  task: "Task for Elmar",
  linkedin_task: "LinkedIn task for Elmar",
  send: "Send email",
  pause: "Pause sequence",
};

function bodyOf(a: ActionItem): { field: string; value: string } {
  const p = a.payload ?? {};
  if (a.draft?.body !== undefined) return { field: "body", value: a.draft.body ?? "" };
  if (typeof p.body === "string") return { field: "body", value: p.body };
  if (typeof p.text === "string") return { field: "text", value: p.text };
  return { field: "", value: "" };
}

function ActionCard({ a, onChange, blocked }: { a: ActionItem; onChange: () => void; blocked: boolean }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const b = bodyOf(a);
  const [text, setText] = useState(b.value);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const ev = (a.evidence ?? []) as (Evidence | string)[];

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      onChange();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={`card action ${blocked ? "blocked" : ""}`}>
      <div className="action-head">
        <div>
          <div className="action-who">
            {ACTION_LABEL[a.type] ?? a.type} for{" "}
            <Link to={`/contacts/${a.contact_id}`}>{a.contact_name || a.contact_email || `contact ${a.contact_id}`}</Link>
          </div>
          <div className="row wrap small muted">
            {a.sender_key && <span>Sender {a.sender_key}</span>}
            {a.workflow && <span>from {a.workflow === "cycle" ? "the cycle" : a.workflow}</span>}
            {a.deal_id ? <Link to={`/deals/${a.deal_id}`}>Open deal</Link> : null}
          </div>
        </div>
        <span className="spacer" />
        <div className="row wrap">
          <TierChip tier={a.tier} />
          {a.blocked_guard ? <Chip tone="red">Blocked by {a.blocked_guard}</Chip> : <StatusChip status={a.status} />}
        </div>
      </div>
      {a.reason && <p className={blocked ? "reason block-reason" : "reason"}>{a.reason}</p>}
      {(a.draft?.subject || typeof a.payload?.subject === "string") && (
        <div className="small">
          <strong>Subject:</strong> {a.draft?.subject ?? String(a.payload?.subject)}
          {a.draft?.is_template && <Chip tone="amber">template</Chip>}
        </div>
      )}
      {editing ? (
        <textarea className="edit" value={text} onChange={(e) => setText(e.target.value)} rows={6} />
      ) : (
        b.value && <pre className="draft">{b.value}</pre>
      )}
      {ev.length > 0 && (
        <div>
          <button className="link" onClick={() => setOpen(!open)}>
            {open ? "Hide" : "Show"} evidence ({ev.length})
          </button>
          {open && (
            <ul className="evidence">
              {ev.map((e, i) => (
                <li key={i} style={{ whiteSpace: "pre-wrap" }}>{evidenceText(e)}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {err && <div className="inline-error">{err}</div>}
      {!blocked && a.status === "proposed" && (
        <div className="action-buttons">
          <button className="btn primary" disabled={busy} onClick={() => act(() => approveAction(a.id))}>
            Accept
          </button>
          <button className="btn danger" disabled={busy} onClick={() => act(() => rejectAction(a.id))}>
            Reject
          </button>
          {b.field &&
            (editing ? (
              <>
                <button
                  className="btn"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      await editAction(a.id, { [b.field]: text });
                      setEditing(false);
                    })
                  }
                >
                  Save edit
                </button>
                <button className="btn ghost" onClick={() => setEditing(false)}>
                  Cancel
                </button>
              </>
            ) : (
              <button className="btn" onClick={() => setEditing(true)}>
                Edit
              </button>
            ))}
        </div>
      )}
    </div>
  );
}

export default function ApprovalQueue() {
  const [tab, setTab] = useState<"proposed" | "blocked">("proposed");
  const [sender, setSender] = useState("");
  const [workflow, setWorkflow] = useState("");
  const [tier2, setTier2] = useState<boolean | null>(null);
  useEffect(() => {
    getReviewSettings()
      .then((r) => setTier2(r.tier2_review))
      .catch(() => setTier2(null));
  }, []);
  const flipTier2 = async (on: boolean) => {
    setTier2(on);
    try {
      setTier2((await setTier2Review(on)).tier2_review);
      setMsg(on ? "Tier 2 review is on: from the next cycle, Tier 2 enrolments wait here." : "Tier 2 review is off: from the next cycle, Tier 2 enrolments go out without waiting here (the safety rules still apply).");
    } catch (e) {
      setBulkErr((e as Error).message);
    }
  };
  const [msg, setMsg] = useState<string | null>(null);
  const [bulkErr, setBulkErr] = useState<string | null>(null);
  const { data, error, loading, reload } = useLoad(() => getActions(), []);

  const all = data ?? [];
  const senders = useMemo(() => [...new Set(all.map((a) => a.sender_key).filter(Boolean))] as string[], [all]);
  const workflows = useMemo(() => [...new Set(all.map((a) => a.workflow).filter(Boolean))] as string[], [all]);
  const isBlocked = (a: ActionItem) => a.status === "blocked" || !!a.blocked_guard;
  const shown = all
    .filter((a) => (tab === "blocked" ? isBlocked(a) : a.status === "proposed" && !isBlocked(a)))
    .filter((a) => !sender || a.sender_key === sender)
    .filter((a) => !workflow || a.workflow === workflow);
  const proposedCount = all.filter((a) => a.status === "proposed" && !isBlocked(a)).length;
  const blockedCount = all.filter(isBlocked).length;

  return (
    <Page
      title="Approval queue"
      sub="Everything the system wants to send or create waits here for you. Accept, edit or reject each item; the safety rules still check every approval."
      actions={
        <label className="toggle" title="When on, Tier 2 enrolments wait in this queue for approval">
          <input
            type="checkbox"
            checked={!!tier2}
            disabled={tier2 === null}
            onChange={(e) => flipTier2(e.target.checked)}
          />
          Tier 2 review {tier2 === null ? "" : tier2 ? "on" : "off"}
        </label>
      }
    >
      <div className="tabs">
        <button className={tab === "proposed" ? "active" : ""} onClick={() => setTab("proposed")}>
          Proposed <span className="count">{proposedCount}</span>
        </button>
        <button className={tab === "blocked" ? "active" : ""} onClick={() => setTab("blocked")}>
          Blocked by safety rules <span className="count red">{blockedCount}</span>
        </button>
      </div>
      <div className="toolbar">
        <select value={sender} onChange={(e) => setSender(e.target.value)}>
          <option value="">All senders</option>
          {senders.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select value={workflow} onChange={(e) => setWorkflow(e.target.value)}>
          <option value="">All workflows</option>
          {workflows.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </div>
      {msg && <div className="notice">{msg}</div>}
      {bulkErr && <div className="inline-error">{bulkErr}</div>}
      <State
        loading={loading}
        error={error}
        onRetry={reload}
        empty={shown.length === 0}
        emptyText={tab === "blocked" ? "Nothing has been blocked. The safety rules have not had to stop anything." : "Nothing waiting for approval. To load data, go to Workflows and press Run cycle."}
      >
        <div className="stack">
          {shown.map((a) => (
            <ActionCard key={a.id} a={a} blocked={tab === "blocked"} onChange={reload} />
          ))}
        </div>
      </State>
    </Page>
  );
}
