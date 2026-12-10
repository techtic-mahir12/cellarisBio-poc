import { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";

import { DealDetail as Deal, Evidence, getDeal, Message } from "../api";
import { Chip, dt, Json, Page, pct, State, StatusChip, TierChip, TypeChip, useLoad } from "../ui";

/** Wrap every evidence quote found inside the body in <mark>. */
function highlight(body: string, quotes: string[]): ReactNode {
  const qs = quotes.filter((q) => q && body.includes(q));
  if (qs.length === 0) return body;
  const esc = qs.map((q) => q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const parts = body.split(new RegExp(`(${esc.join("|")})`, "g"));
  return parts.map((p, i) => (qs.includes(p) ? <mark key={i}>{p}</mark> : <span key={i}>{p}</span>));
}

export default function DealDetail() {
  const { id } = useParams();
  const { data: d, error, loading, reload } = useLoad<Deal>(() => getDeal(Number(id)), [id]);
  const changes = d?.stage_changes ?? [];
  const evidence: Evidence[] = changes.flatMap((c) => c.evidence ?? []);
  const quotesFor = (m: Message) =>
    evidence.filter((e) => !e.message_id || e.message_id === m.message_id).map((e) => e.quote ?? e.text ?? "");

  return (
    <Page title={d ? `Deal ${d.id}: ${d.contact_name ?? d.organization ?? ""}` : "Deal"} sub="Thread, stage reasoning, drafts, enrolments and audit trail.">
      <State loading={loading} error={error} onRetry={reload} empty={!d}>
        {d && (
          <>
            <div className="card row wrap">
              <Chip tone="blue">Stage: {d.stage}</Chip>
              <TypeChip t={d.deal_type} />
              <TierChip tier={d.tier} />
              {d.in_review && <Chip tone="amber">in review</Chip>}
              {d.ambiguous && <Chip tone="amber">ambiguous</Chip>}
              <span>Confidence: {pct(d.stage_confidence)}</span>
              <span>Win chance: {d.win_prob == null ? "not enough data" : pct(d.win_prob)}</span>
              {d.contact_id && <Link to={`/contacts/${d.contact_id}`}>Contact</Link>}
            </div>
            <div className="grid2">
              <div>
                <h2>Thread</h2>
                <div className="stack">
                  {(d.messages ?? []).length === 0 && <div className="state">No messages.</div>}
                  {(d.messages ?? []).map((m) => (
                    <div key={m.message_id} className={`msg ${m.direction}`}>
                      <div className="msg-head">
                        <strong>{m.sender}</strong>
                        <Chip tone={m.direction === "inbound" ? "blue" : "gray"}>{m.direction}</Chip>
                        {m.automated && <Chip tone="amber">automated</Chip>}
                        <span className="spacer" />
                        <span className="muted small">
                          {m.message_id} · {dt(m.sent_at)}
                        </span>
                      </div>
                      <div className="msg-body">{highlight(m.body, quotesFor(m))}</div>
                    </div>
                  ))}
                </div>
              </div>
              <div>
                <h2>Stage history</h2>
                <div className="stack">
                  {changes.length === 0 && <div className="state">No stage changes.</div>}
                  {changes.map((c, i) => (
                    <div className="card" key={i}>
                      <div className="row wrap">
                        <strong>
                          {c.from_stage ?? "start"} → {c.to_stage}
                        </strong>
                        <StatusChip status={c.status} />
                        {c.ambiguous && <Chip tone="amber">ambiguous</Chip>}
                        <Chip>{c.method ?? "rule"}</Chip>
                        <span className="spacer" />
                        <span className="small">conf {pct(c.confidence)}</span>
                      </div>
                      {c.status === "review" && (
                        <div className="notice amber">Held for review: the confidence was low, the thread is ambiguous, or a check failed.</div>
                      )}
                      {c.reason && <p className="small">{c.reason}</p>}
                      {(c.evidence ?? []).map((e, j) => (
                        <blockquote key={j}>
                          “{e.quote ?? e.text}” <span className="muted small">{e.message_id}</span>
                        </blockquote>
                      ))}
                    </div>
                  ))}
                </div>
                <h2>Drafts</h2>
                <div className="stack">
                  {(d.drafts ?? []).length === 0 && <div className="state">No drafts.</div>}
                  {(d.drafts ?? []).map((x, i) => (
                    <div className="card" key={i}>
                      <div className="row wrap">
                        <strong>{x.subject}</strong>
                        {x.voice && <Chip tone="purple">{x.voice}</Chip>}
                        {x.is_template && <Chip tone="amber">template</Chip>}
                        {x.folder && <Chip>{x.folder}</Chip>}
                      </div>
                      <pre className="draft">{x.body}</pre>
                    </div>
                  ))}
                </div>
                <h2>Enrolments</h2>
                <div className="card">
                  {(d.enrolments ?? []).length === 0 ? (
                    <span className="muted">None.</span>
                  ) : (
                    (d.enrolments ?? []).map((e, i) => (
                      <div key={i} className="row wrap small">
                        <StatusChip status={e.status} /> {e.bucket_key} <span className="muted">{e.platform}</span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
            <h2>Audit trail</h2>
            <div className="card">
              {(d.audit ?? []).length === 0 && <span className="muted">No audit entries.</span>}
              {(d.audit ?? []).map((a) => (
                <details key={a.id}>
                  <summary>
                    <Chip>{a.actor}</Chip> {a.event} <span className="muted small">{dt(a.created_at)}</span>
                  </summary>
                  <Json value={a.detail} />
                </details>
              ))}
            </div>
          </>
        )}
      </State>
    </Page>
  );
}
