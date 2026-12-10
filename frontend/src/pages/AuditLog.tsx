import { Fragment, useEffect, useState } from "react";

import { getAudit } from "../api";
import { Chip, dt, Json, Page, State, useLoad } from "../ui";

export default function AuditLog() {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTerm(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const { data, error, loading, reload } = useLoad(() => getAudit(term, 500), [term]);
  const rows = data ?? [];
  const [open, setOpen] = useState<number | null>(null);
  return (
    <Page title="Audit log" sub="Every merge, block, stage change, routing decision and action, with actor.">
      <div className="toolbar">
        <input placeholder="Search events, entities, detail" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="spacer" />
        <span className="muted small">
          {rows.length >= 500 ? "Newest 500 entries. Search to find older ones." : `${rows.length} entries`}
        </span>
      </div>
      <State loading={loading} error={error} onRetry={reload} empty={rows.length === 0} emptyText="No audit entries match.">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Actor</th>
                <th>Event</th>
                <th>Entity</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <Fragment key={r.id}>
                  <tr onClick={() => setOpen(open === r.id ? null : r.id)} className="clickable">
                    <td className="small">{dt(r.created_at)}</td>
                    <td>
                      <Chip tone={r.actor === "claude" ? "purple" : r.actor === "user" ? "blue" : "gray"}>{r.actor}</Chip>
                    </td>
                    <td>{r.event}</td>
                    <td className="small">
                      {r.entity} {r.entity_id}
                    </td>
                    <td className="small muted">{open === r.id ? "Hide" : "Detail"}</td>
                  </tr>
                  {open === r.id && (
                    <tr>
                      <td colSpan={5}>
                        <Json value={r.detail ?? {}} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </State>
    </Page>
  );
}
