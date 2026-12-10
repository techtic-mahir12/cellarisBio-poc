import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { AttemptResult, attemptAction, ContactDetail, getContact, suppressContact } from "../api";
import { bucketLabel, Chip, fmt, guardLabel, Page, personName, platformName, readable, senderName, State, StatusChip, TierChip, TypeChip, useLoad } from "../ui";

const SUPPRESSION_REASON: Record<string, string> = {
  opt_out: "the contact opted out",
  bounce: "the email bounced",
  complaint: "a spam complaint",
  manual: "stopped by a user",
};

export function ContactPage() {
  const { id } = useParams();
  const { data: c, error, loading, reload } = useLoad<ContactDetail>(() => getContact(Number(id)), [id]);
  const [res, setRes] = useState<AttemptResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const email = c?.email ?? c?.email_norm ?? "";
  const run = async (fn: () => Promise<unknown>) => {
    setErr(null);
    setBusy(true);
    try {
      await fn();
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const sender = c?.sender_key && c.sender_key !== "elmar" ? c.sender_key : "alexa";
  const actions = c && (
    <>
      <button
        className="btn"
        disabled={busy}
        title="Ask to put this contact in an automated sequence. The safety rules decide."
        onClick={() => run(async () => setRes(await attemptAction(email, "enrol", sender, sender === "amanda" ? "instantly" : "apollo")))}
      >
        Enrol in automated sequence
      </button>
      {c.status !== "suppressed" && (
        <button
          className="btn danger"
          disabled={busy}
          onClick={() => window.confirm(`Stop all outreach to ${email}? Every platform will be blocked.`) && run(() => suppressContact(email))}
        >
          Stop all outreach
        </button>
      )}
    </>
  );
  return (
    <Page
      title={c ? personName(c) : "Contact"}
      sub={c ? [c.title, c.organization].filter(Boolean).join(", ") || undefined : undefined}
      actions={actions}
    >
      <State loading={loading} error={error} onRetry={reload} empty={!c}>
        {c && (
          <>
            <div className="card row wrap">
              <TierChip tier={c.tier} />
              <TypeChip t={c.deal_type} />
              <StatusChip status={c.status} />
              {c.sender_key && <Chip tone="purple">Sender: {senderName(c.sender_key)}</Chip>}
              <span className="small">{c.email ?? c.email_norm}</span>
            </div>
            {res && (
              <div className={res.allowed ? "notice" : "notice red"}>
                {res.allowed
                  ? "Enrolled: the sequence accepted this contact."
                  : `Refused by ${guardLabel(res.guard)}: ${readable(res.reason) || "not allowed"}.`}
              </div>
            )}
            {err && <div className="inline-error">{err}</div>}
            {c.suppression && (
              <div className="notice red">
                Outreach stopped ({SUPPRESSION_REASON[c.suppression.reason] ?? readable(c.suppression.reason)}
                {c.suppression.source_platform ? `, reported by ${platformName(c.suppression.source_platform)}` : ""}). No platform will
                contact this person.
              </div>
            )}
            <div className="grid2">
              <div className="card">
                <h3>Scores</h3>
                <table className="plain">
                  <thead>
                    <tr>
                      <th />
                      <th>Raw</th>
                      <th>Bot-adjusted</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>ICP score</td>
                      <td colSpan={2}>{fmt(c.icp_score, 0)} / 100</td>
                    </tr>
                    <tr>
                      <td>Engagement</td>
                      <td>{fmt(c.engagement_raw, 1)}</td>
                      <td>
                        <strong>{fmt(c.engagement_score, 1)}</strong>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div className="card">
                <h3>Merged sources</h3>
                {(c.sources ?? []).length === 0 && <span className="muted">No sources.</span>}
                {(c.sources ?? []).map((s, i) => (
                  <div key={i} className="row wrap small">
                    <Chip tone="blue">{platformName(s.platform)}</Chip> <code>{s.external_id}</code>
                    {(s.merge_rule || s.merge_reason) && <Chip tone="amber">{s.merge_rule} {s.merge_reason}</Chip>}
                  </div>
                ))}
                {(c.merges ?? []).map((m, i) => (
                  <div key={i} className="small muted">
                    {m.decided_by === "pending_review" ? "Possible job change, waiting for review" : "Merged"} by rule {m.rule_id} (record {m.merged_id}, score {fmt(m.score)})
                  </div>
                ))}
              </div>
              <div className="card">
                <h3>Enrolments</h3>
                {(c.enrolments ?? []).length === 0 && <span className="muted">None.</span>}
                {(c.enrolments ?? []).map((e, i) => (
                  <div key={i} className="row wrap small">
                    <StatusChip status={e.status} /> {bucketLabel(e.bucket_key) || platformName(e.platform)}
                    {e.paused_reason && <span className="muted">({readable(e.paused_reason)})</span>}
                  </div>
                ))}
              </div>
              <div className="card">
                <h3>Deals</h3>
                {(c.deals ?? []).length === 0 && <span className="muted">None.</span>}
                {(c.deals ?? []).map((d) => (
                  <div key={d.id} className="row wrap small">
                    <Link to={`/deals/${d.id}`}>Deal {d.id}</Link> <Chip tone="blue">{d.stage}</Chip> <TypeChip t={d.deal_type} />
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </State>
    </Page>
  );
}
