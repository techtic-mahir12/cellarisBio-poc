import { ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { DashboardFilters, getDashboard, STAGES } from "../api";
import { Chip, dt, Json, Page, State, StatusChip, useLoad } from "../ui";

const C1 = "#94a3b8";
const C2 = "#2563eb";
const C3 = "#0d9488";

function Panel({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <div className="card panel">
      <h3>{title}</h3>
      {note && <p className="muted small">{note}</p>}
      {children}
    </div>
  );
}

const isNum = (v: unknown): v is number => typeof v === "number";
const isRecord = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

function Bars({ data, keys }: { data: Record<string, unknown>[]; keys: string[] }) {
  const colors = [C1, C2, C3];
  return (
    <div className="chart">
      <ResponsiveContainer width="100%" height={220}>
        <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
          <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
          <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
          <Tooltip />
          {keys.length > 1 && <Legend />}
          {keys.map((k, i) => (
            <Bar key={k} dataKey={k} fill={colors[i % 3]} radius={[3, 3, 0, 0]} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

type Rec = Record<string, unknown>;
const num = (v: unknown): number | undefined => (typeof v === "number" ? v : undefined);
const pct = (v: unknown, d = 1) => (typeof v === "number" ? `${(v * 100).toFixed(d)}%` : "–");
const money = (v: unknown) => (typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : "–");
const label = (k: string) => k.replace(/_/g, " ");

interface DomainRow {
  domain: string;
  spf?: string;
  dkim?: string;
  dmarc?: string;
  mx?: string;
  healthy?: boolean;
  problem?: string | null;
  metrics?: { sent_30d?: number; bounce_rate?: number; complaint_rate?: number };
}
interface SenderRow {
  key: string;
  name?: string;
  channel?: string;
  health_status?: string;
  paused?: boolean;
  daily_cap?: number;
  active_enrolments?: number;
  domains?: DomainRow[];
}
interface Extra {
  prospecting?: Rec[];
  sender_health?: { thresholds?: { bounce_rate?: number; complaint_rate?: number }; senders?: SenderRow[] };
  webinar?: Rec;
  chatbot?: { sessions?: number; qualified?: number; escalated?: number; leads?: { session_id: number; qualified?: boolean; escalated?: boolean; lead?: Rec }[] };
  tasks?: { total?: number; by_status?: Record<string, number>; by_kind?: Record<string, number>; recent?: Rec[] };
  pipeline_conversion?: { funnel?: { stage: string; reached: number; to_next_rate: number | null }[]; deals?: number; won?: number; win_rate?: number };
  forecast?: { expected_value?: number; deals_used?: number; deals_missing_value_or_prob?: number; by_stage?: Record<string, unknown>; formula?: string };
  actions?: Record<string, number>;
}

const DnsChip = ({ name, v }: { name: string; v?: string }) => (
  <Chip tone={v === "pass" ? "green" : "red"} title={`${name}: ${v ?? "missing"}`}>
    {name} {v === "pass" ? "pass" : "fail"}
  </Chip>
);

const healthTone = (s?: string) => (s === "healthy" ? "green" : s === "degraded" ? "amber" : s === "unhealthy" ? "red" : "gray");

function CountList({ data, empty = "None." }: { data?: Record<string, number>; empty?: string }) {
  const e = Object.entries(data ?? {});
  if (e.length === 0) return <div className="muted">{empty}</div>;
  return (
    <div className="chips">
      {e.map(([k, v]) => (
        <Chip key={k}>
          {label(k)}: {v}
        </Chip>
      ))}
    </div>
  );
}

function countBy(rows: Rec[], key: string): Record<string, number> {
  const out: Record<string, number> = {};
  rows.forEach((r) => {
    const k = String(r[key] ?? "unknown");
    out[k] = (out[k] ?? 0) + 1;
  });
  return out;
}

export default function Dashboard() {
  const [f, setF] = useState<DashboardFilters>({});
  const [applied, setApplied] = useState<DashboardFilters>({});
  const { data, error, loading, reload } = useLoad(() => getDashboard(applied), [applied]);
  const set = (k: keyof DashboardFilters, v: string) => setF((x) => ({ ...x, [k]: v }));
  const m = data?.metrics ?? {};

  const pipeline = STAGES.map((s) => ({ name: s, deals: m.pipeline_by_stage?.[s] ?? 0 }));
  const x = (data ?? {}) as unknown as Extra;
  const campaignNames = Object.fromEntries(
    ((data as unknown as { campaigns?: { campaign: string; name: string }[] })?.campaigns ?? []).map((c) => [c.campaign, c.name]),
  );
  const campaigns = Object.entries(m.campaign_delivery ?? {}).map(([id, v]) => ({
    name: (campaignNames[id] ?? id).slice(0, 28),
    ...v,
  }));
  const w = (x.webinar ?? m.webinar ?? {}) as Rec;
  const senders = x.sender_health?.senders ?? [];
  const prospects = x.prospecting ?? [];
  const funnel = x.pipeline_conversion?.funnel ?? [];
  const fc = x.forecast;
  const chat = x.chatbot;
  const tasks = x.tasks;

  return (
    <Page
      title="Dashboard"
      sub="One view across every channel. Raw counts include bot and scanner clicks; adjusted counts leave them out."
      actions={
        <>
          <span className="muted small">Refreshed {dt(data?.refreshed_at)}</span>
          <button className="btn" onClick={reload}>
            Refresh
          </button>
        </>
      }
    >
      <form
        className="toolbar filters"
        onSubmit={(e) => {
          e.preventDefault();
          setApplied(f);
        }}
      >
        <label>
          From <input type="date" value={f.date_from ?? ""} onChange={(e) => set("date_from", e.target.value)} />
        </label>
        <label>
          To <input type="date" value={f.date_to ?? ""} onChange={(e) => set("date_to", e.target.value)} />
        </label>
        <select value={f.sender ?? ""} onChange={(e) => set("sender", e.target.value)}>
          <option value="">All senders</option>
          <option>elmar</option>
          <option>alexa</option>
          <option>amanda</option>
        </select>
        <select value={f.channel ?? ""} onChange={(e) => set("channel", e.target.value)}>
          <option value="">All channels</option>
          <option>outlook</option>
          <option>apollo</option>
          <option>instantly</option>
          <option>ses</option>
        </select>
        <select value={f.tier ?? ""} onChange={(e) => set("tier", e.target.value)}>
          <option value="">All tiers</option>
          <option value="1">Tier 1</option>
          <option value="2">Tier 2</option>
          <option value="3">Tier 3</option>
        </select>
        <select value={f.deal_type ?? ""} onChange={(e) => set("deal_type", e.target.value)}>
          <option value="">All deal types</option>
          <option>OTI</option>
          <option>MT_REAGENTS</option>
          <option>MT_SERVICES</option>
        </select>
        <input placeholder="Campaign" value={f.campaign ?? ""} onChange={(e) => set("campaign", e.target.value)} />
        <button className="btn primary" type="submit">
          Apply
        </button>
        <button
          className="btn ghost"
          type="button"
          onClick={() => {
            setF({});
            setApplied({});
          }}
        >
          Clear
        </button>
      </form>
      {(data?.errors ?? []).length > 0 && (
        <div className="notice red">
          {data?.errors?.map((e, i) => (
            <div key={i}>{String(e)}</div>
          ))}
        </div>
      )}
      <State loading={loading} error={error} onRetry={reload} empty={!data} emptyText="No dashboard data. Run a cycle first.">
        <div className="kpis">
          <div className="kpi">
            <div className="muted small">Unique contacts</div>
            <div className="big">{m.unique_contacts ?? "–"}</div>
          </div>
          <div className="kpi">
            <div className="muted small">Webinar attendees / registrants</div>
            <div className="big">
              {m.webinar?.attendees ?? "–"} / {m.webinar?.registrants ?? "–"}
            </div>
          </div>
          <div className="kpi">
            <div className="muted small">Chatbot leads (escalations)</div>
            <div className="big">
              {m.chatbot?.leads ?? "–"} ({m.chatbot?.escalations ?? "–"})
            </div>
          </div>
        </div>
        <div className="grid2">
          <Panel title="Pipeline by stage" note="Deals per stage.">
            <Bars data={pipeline} keys={["deals"]} />
          </Panel>
          <Panel title="Campaign delivery and engagement" note="Opens and clicks, raw (grey) vs bot-adjusted.">
            {campaigns.length === 0 ? (
              <div className="muted">No campaigns.</div>
            ) : (
              <Bars
                data={campaigns.flatMap((c) => [
                  { name: `${c.name} opens`, raw: c.opens_raw, adjusted: c.opens_adjusted },
                  { name: `${c.name} clicks`, raw: c.clicks_raw, adjusted: c.clicks_adjusted },
                ])}
                keys={["raw", "adjusted"]}
              />
            )}
            {campaigns.map((c) => (
              <div key={c.name} className="small muted">
                {c.name}: {c.delivered} delivered
              </div>
            ))}
          </Panel>
          <Panel title="Webinar attendance">
            <Bars
              data={[
                { name: "Registrants", n: m.webinar?.registrants ?? 0 },
                { name: "Attendees", n: m.webinar?.attendees ?? 0 },
                { name: "No-shows", n: m.webinar?.no_shows ?? 0 },
                { name: "Q&A askers", n: m.webinar?.qa_askers ?? 0 },
              ]}
              keys={["n"]}
            />
          </Panel>
        </div>
        <div className="stack">
          <Panel title="Prospecting" note="Top-scored prospects by ICP score and engagement (adjusted = bot-filtered).">
            {prospects.length === 0 ? (
              <div className="muted">No prospects.</div>
            ) : (
              <>
                <div className="chips">
                  {Object.entries(countBy(prospects, "tier")).map(([k, v]) => (
                    <Chip key={k}>Tier {k}: {v}</Chip>
                  ))}
                  {Object.entries(countBy(prospects, "deal_type")).map(([k, v]) => (
                    <Chip key={k} tone="blue">{k}: {v}</Chip>
                  ))}
                </div>
                <table className="plain">
                  <thead>
                    <tr><th>Name</th><th>Organisation</th><th>Tier</th><th>Deal type</th><th>ICP</th><th>Engagement raw</th><th>Engagement adj.</th></tr>
                  </thead>
                  <tbody>
                    {prospects.map((p, i) => (
                      <tr key={String(p.contact_id ?? i)}>
                        <td title={String(p.email ?? "")}>
                          {p.contact_id ? <Link to={`/contacts/${p.contact_id}`}>{String(p.name ?? "")}</Link> : String(p.name ?? "")}
                        </td>
                        <td>{String(p.org ?? "")}</td>
                        <td>{String(p.tier ?? "–")}</td>
                        <td>{String(p.deal_type ?? "–")}</td>
                        <td>{num(p.icp_score)?.toFixed(1) ?? "–"}</td>
                        <td>{num(p.engagement_raw)?.toFixed(2) ?? "–"}</td>
                        <td>{num(p.engagement_adjusted)?.toFixed(2) ?? "–"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </Panel>

          <Panel title="Sender and domain health" note={x.sender_health?.thresholds ? `Thresholds: bounce ${pct(x.sender_health.thresholds.bounce_rate)}, complaint ${pct(x.sender_health.thresholds.complaint_rate, 2)}.` : undefined}>
            {senders.length === 0 ? (
              <div className="muted">No sender data.</div>
            ) : (
              senders.map((s) => (
                <div key={s.key} className="sender-block">
                  <div className="sender-head">
                    <strong>{s.name ?? s.key}</strong>
                    <Chip tone={healthTone(s.health_status)}>{s.health_status ?? "unknown"}</Chip>
                    <span className="muted small">
                      {s.channel} - cap {s.daily_cap ?? "–"}/day - {s.active_enrolments ?? 0} active enrolments{s.paused ? " - paused" : ""}
                    </span>
                  </div>
                  <table className="plain">
                    <thead>
                      <tr><th>Domain</th><th>SPF</th><th>DKIM</th><th>DMARC</th><th>MX</th><th>Sent 30d</th><th>Bounce</th><th>Complaint</th><th>Status</th></tr>
                    </thead>
                    <tbody>
                      {(s.domains ?? []).map((d) => (
                        <tr key={d.domain}>
                          <td>{d.domain}</td>
                          <td><DnsChip name="SPF" v={d.spf} /></td>
                          <td><DnsChip name="DKIM" v={d.dkim} /></td>
                          <td><DnsChip name="DMARC" v={d.dmarc} /></td>
                          <td><DnsChip name="MX" v={d.mx} /></td>
                          <td>{d.metrics?.sent_30d ?? "–"}</td>
                          <td>{pct(d.metrics?.bounce_rate, 1)}</td>
                          <td>{pct(d.metrics?.complaint_rate, 2)}</td>
                          <td>
                            <Chip tone={d.healthy === false ? "red" : "green"} title={d.problem ?? undefined}>
                              {d.healthy === false ? "unhealthy" : "healthy"}
                            </Chip>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {(s.domains ?? []).filter((d) => d.problem).map((d) => (
                    <div key={d.domain} className="small muted">{d.domain}: {d.problem}</div>
                  ))}
                </div>
              ))
            )}
          </Panel>
        </div>
        <div className="grid2">
          <Panel title="Pipeline conversion" note={`${x.pipeline_conversion?.deals ?? "–"} deals, ${x.pipeline_conversion?.won ?? "–"} won, win rate ${pct(x.pipeline_conversion?.win_rate)}.`}>
            {funnel.length === 0 ? (
              <div className="muted">No funnel data.</div>
            ) : (
              <table className="plain">
                <thead><tr><th>Stage</th><th>Reached</th><th></th><th>To next stage</th></tr></thead>
                <tbody>
                  {funnel.map((f2) => (
                    <tr key={f2.stage}>
                      <td>{f2.stage}</td>
                      <td>{f2.reached}</td>
                      <td className="barcell"><div className="funnel-bar" style={{ width: `${Math.min(100, (f2.reached / Math.max(1, funnel[0].reached)) * 100)}%` }} /></td>
                      <td>{pct(f2.to_next_rate)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
          <Panel title="Forecast" note={fc?.formula}>
            <div className="kpis">
              <div className="kpi"><div className="muted small">Expected value (weighted)</div><div className="big">{money(fc?.expected_value)}</div></div>
              <div className="kpi"><div className="muted small">Open deals used</div><div className="big">{fc?.deals_used ?? "–"}</div></div>
            </div>
            {(fc?.deals_missing_value_or_prob ?? 0) > 0 && (
              <div className="notice amber">{fc?.deals_missing_value_or_prob} deals missing value or probability, excluded from the forecast.</div>
            )}
            {Object.keys(fc?.by_stage ?? {}).length > 0 && (
              <table className="plain">
                <tbody>
                  {Object.entries(fc?.by_stage ?? {}).map(([k, v]) => (
                    <tr key={k}><td>{k}</td><td>{typeof v === "number" ? money(v) : JSON.stringify(v)}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
          <Panel title="Chatbot leads" note="Sessions from the website assistant.">
            <div className="kpis">
              <div className="kpi"><div className="muted small">Sessions</div><div className="big">{chat?.sessions ?? "–"}</div></div>
              <div className="kpi"><div className="muted small">Qualified leads</div><div className="big">{chat?.qualified ?? m.chatbot?.leads ?? "–"}</div></div>
              <div className="kpi"><div className="muted small">Escalations</div><div className="big">{chat?.escalated ?? m.chatbot?.escalations ?? "–"}</div></div>
            </div>
            {(chat?.leads ?? []).length > 0 && (
              <table className="plain">
                <thead><tr><th>Session</th><th>Lead</th><th>Organisation</th><th>Interest</th><th>Status</th></tr></thead>
                <tbody>
                  {(chat?.leads ?? []).slice(0, 8).map((l) => (
                    <tr key={l.session_id}>
                      <td>{l.session_id}</td>
                      <td>{String(l.lead?.name ?? l.lead?.email ?? "anonymous")}</td>
                      <td>{String(l.lead?.organisation ?? "–")}</td>
                      <td>{String(l.lead?.interest ?? l.lead?.escalation_reason ?? "–")}</td>
                      <td>
                        {l.qualified && <Chip tone="green">qualified</Chip>}
                        {l.escalated && <Chip tone="amber">escalated</Chip>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
          <Panel title="Tasks" note="Open tasks for Elmar by kind.">
            <div className="big">{tasks?.total ?? "–"}</div>
            <div className="muted small">By kind</div>
            <CountList data={tasks?.by_kind} empty="No open tasks." />
            <div className="muted small">By status</div>
            <CountList data={tasks?.by_status} />
            {(tasks?.recent ?? []).length > 0 && (
              <table className="plain">
                <thead><tr><th>Kind</th><th>Contact</th><th>Reason</th></tr></thead>
                <tbody>
                  {(tasks?.recent ?? []).slice(0, 5).map((t, i) => (
                    <tr key={String(t.action_id ?? i)}>
                      <td>{label(String(t.kind ?? ""))}</td>
                      <td>{String(t.contact ?? "")}</td>
                      <td>{String(t.reason ?? "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
          <Panel title="Webinar detail">
            <div className="muted">
              Attendance rate {pct(w.attendance_rate)}; average {num(w.avg_minutes_attended)?.toFixed(1) ?? "–"} minutes attended.
            </div>
          </Panel>
          <Panel title="Actions">
            <CountList data={x.actions} />
          </Panel>
        </div>
      </State>
    </Page>
  );
}
