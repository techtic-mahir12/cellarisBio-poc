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
import { bucketLabel, Chip, dealTypeName, guardLabel, Page, readable, senderName, State, StatusChip, TierChip, useLoad } from "../ui";

const EVIDENCE_KEY: Record<string, string> = {
  tier: "Tier",
  bucket_key: "Sequence",
  icp_score: "ICP score",
  engagement_adjusted: "Engagement (bot-adjusted)",
  signals: "Signals",
  as_of: "As of",
  rule: "Rule",
  detail: "Detail",
  real_clicks: "Real clicks",
  real_replies: "Real replies",
  score: "Score",
  campaign: "Campaign",
  webinar: "Webinar",
  questions: "Questions",
  row_id: "Conference list row",
  session: "Chat session",
  enrollment_id: "Enrolment",
  platform: "Platform",
  external_ref: "Platform reference",
};

const ASKED_FOR: Record<string, string> = { quote: "a quote", cda: "a CDA", custom_project: "a custom project" };

function leadText(l: Record<string, unknown>): string {
  const parts = [
    l.name,
    l.email,
    l.organisation,
    l.research_area && `works on ${l.research_area}`,
    (l.interest || l.deal_type) && `interested in ${dealTypeName(String(l.interest ?? l.deal_type))}`,
    l.escalation_reason && `asked for ${ASKED_FOR[String(l.escalation_reason)] ?? readable(String(l.escalation_reason))}`,
  ];
  return parts.filter(Boolean).map(String).join(", ");
}

function valueText(k: string, v: unknown): string {
  if (k === "bucket_key") return bucketLabel(String(v));
  if (k === "lead" && v && typeof v === "object") return leadText(v as Record<string, unknown>);
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(1);
  if (Array.isArray(v)) return v.map((x) => valueText("", x)).join("; ");
  if (v && typeof v === "object") {
    const on = Object.entries(v as Record<string, unknown>).filter(([, x]) => x !== null && x !== false && x !== "");
    return on.length === 0 ? "none" : on.map(([kk, x]) => (x === true ? readable(kk) : `${readable(kk)} ${valueText(kk, x)}`)).join(", ");
  }
  return readable(String(v));
}

function evidenceText(e: Evidence | string): string {
  if (typeof e === "string") return readable(e);
  const r = e as Record<string, unknown>;
  if (e.quote || e.text) return `${e.message_id ? `[${e.message_id}] ` : ""}${e.quote ?? e.text}`;
  if (Array.isArray(r.transcript)) {
    const lead = r.lead && typeof r.lead === "object" ? ` Visitor: ${leadText(r.lead as Record<string, unknown>)}.` : "";
    return `Chat transcript.${lead}\n${(r.transcript as string[]).join("\n")}`;
  }
  return Object.entries(r)
    .filter(([, v]) => v !== null && v !== "")
    .map(([k, v]) => (k === "lead" ? `Lead: ${valueText(k, v)}` : `${EVIDENCE_KEY[k] ?? readable(k)}: ${valueText(k, v)}`))
    .join(" · ");
}

type Decided = { status?: string; blocked_guard?: string | null; reason?: string | null; error?: string | null };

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

function ActionCard({ a, onChange, blocked }: { a: ActionItem; onChange: (msg: string) => void; blocked: boolean }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const b = bodyOf(a);
  const [text, setText] = useState(b.value);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const ev = (a.evidence ?? []) as (Evidence | string)[];

  const what = `${ACTION_LABEL[a.type] ?? readable(a.type)} for ${a.contact_name || a.contact_email || `contact ${a.contact_id}`}`;
  const act = async (fn: () => Promise<string>) => {
    setBusy(true);
    setErr(null);
    try {
      onChange(await fn());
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
            {ACTION_LABEL[a.type] ?? readable(a.type)} for{" "}
            <Link to={`/contacts/${a.contact_id}`}>{a.contact_name || a.contact_email || `contact ${a.contact_id}`}</Link>
          </div>
          <div className="row wrap small muted">
            {a.sender_key && <span>Sender {senderName(a.sender_key)}</span>}
            {a.workflow && <span>from {a.workflow === "cycle" ? "the cycle" : a.workflow}</span>}
            {a.deal_id ? <Link to={`/deals/${a.deal_id}`}>Open deal</Link> : null}
          </div>
        </div>
        <span className="spacer" />
        <div className="row wrap">
          <TierChip tier={a.tier} />
          {a.blocked_guard ? (
            <Chip tone="red" title={guardLabel(a.blocked_guard)}>
              Blocked by {a.blocked_guard}
            </Chip>
          ) : (
            <StatusChip status={a.status} />
          )}
        </div>
      </div>
      {a.reason && <p className={blocked ? "reason block-reason" : "reason"}>{readable(a.reason)}</p>}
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
          <button
            className="btn primary"
            disabled={busy}
            onClick={() =>
              act(async () => {
                const r = (await approveAction(a.id)) as Decided;
                if (r.error) return `Accepted “${what}”, but it could not be carried out yet (${r.error}). It stays approved and can be retried.`;
                if (r.status === "blocked")
                  return `Accepted “${what}”, but ${guardLabel(r.blocked_guard)} stopped it. It is now under Blocked by safety rules.`;
                return `Accepted and done: ${what}.`;
              })
            }
          >
            Accept
          </button>
          <button
            className="btn danger"
            disabled={busy}
            onClick={() =>
              act(async () => {
                await rejectAction(a.id);
                return `Rejected: ${what}. Nothing was sent.`;
              })
            }
          >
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
                      return `Saved your edit to the ${ACTION_LABEL[a.type] ?? "item"} for ${a.contact_name || a.contact_email || "this contact"}.`;
                    })
                  }
                >
                  Save edit
                </button>
                <button
                  className="btn ghost"
                  onClick={() => {
                    setText(b.value);
                    setEditing(false);
                  }}
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                className="btn"
                onClick={() => {
                  setText(b.value);
                  setEditing(true);
                }}
              >
                Edit
              </button>
            ))}
        </div>
      )}
    </div>
  );
}

const PAGE = 50;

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
    setBulkErr(null);
    try {
      setTier2((await setTier2Review(on)).tier2_review);
      setMsg(on ? "Tier 2 review is on: from the next cycle, Tier 2 enrolments wait here." : "Tier 2 review is off: from the next cycle, Tier 2 enrolments go out without waiting here (the safety rules still apply).");
    } catch (e) {
      setTier2(!on); // the change did not save: show the setting as it still is
      setBulkErr(`Could not change Tier 2 review: ${(e as Error).message}`);
    }
  };
  const [msg, setMsg] = useState<string | null>(null);
  const [bulkErr, setBulkErr] = useState<string | null>(null);
  const [limit, setLimit] = useState(PAGE);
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
        <button className={tab === "proposed" ? "active" : ""} onClick={() => (setTab("proposed"), setLimit(PAGE))}>
          Proposed <span className="count">{proposedCount}</span>
        </button>
        <button className={tab === "blocked" ? "active" : ""} onClick={() => (setTab("blocked"), setLimit(PAGE))}>
          Blocked by safety rules <span className="count red">{blockedCount}</span>
        </button>
      </div>
      <div className="toolbar">
        <select value={sender} aria-label="Sender" onChange={(e) => (setSender(e.target.value), setLimit(PAGE))}>
          <option value="">All senders</option>
          {senders.map((s) => (
            <option key={s} value={s}>
              {senderName(s)}
            </option>
          ))}
        </select>
        <select value={workflow} aria-label="Workflow" onChange={(e) => (setWorkflow(e.target.value), setLimit(PAGE))}>
          <option value="">All workflows</option>
          {workflows.map((s) => (
            <option key={s} value={s}>
              {s === "cycle" ? "Cycle" : s === "attempt" ? "Manual attempts" : s}
            </option>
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
          {shown.slice(0, limit).map((a) => (
            <ActionCard
              key={a.id}
              a={a}
              blocked={tab === "blocked"}
              onChange={(m) => {
                setBulkErr(null);
                setMsg(m);
                reload();
              }}
            />
          ))}
        </div>
        {shown.length > limit && (
          <div className="row">
            <span className="muted small">
              Showing {limit} of {shown.length}.
            </span>
            <button className="btn" onClick={() => setLimit(limit + PAGE)}>
              Show {Math.min(PAGE, shown.length - limit)} more
            </button>
          </div>
        )}
      </State>
    </Page>
  );
}
