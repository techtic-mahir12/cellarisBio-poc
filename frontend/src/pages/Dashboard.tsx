import { ReactNode, useRef, useState } from "react";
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

/** Bar chart; a row's `full` (when given) is the tooltip title, so long names can be shortened on the axis. */
function Bars({
  data,
  keys,
  colors = [C1, C2, C3],
  names = {},
  tilt = false,
}: {
  data: Record<string, unknown>[];
  keys: string[];
  colors?: string[];
  names?: Record<string, string>;
  tilt?: boolean;
}) {
  return (
    <div className="chart">
      <ResponsiveContainer width="100%" height={tilt ? 260 : 220}>
        <BarChart data={data} margin={{ top: 8, right: 8, left: tilt ? 24 : -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
          <XAxis
            dataKey="name"
            tick={{ fontSize: 11 }}
            interval={0}
            angle={tilt ? -25 : 0}
            textAnchor={tilt ? "end" : "middle"}
            height={tilt ? 70 : 30}
          />
          <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
          <Tooltip
            labelFormatter={(l, p) => String((p?.[0]?.payload as Record<string, unknown> | undefined)?.full ?? l)}
          />
          {keys.length > 1 && <Legend />}
          {keys.map((k, i) => (
            <Bar key={k} dataKey={k} name={names[k] ?? k} fill={colors[i % colors.length]} radius={[3, 3, 0, 0]} />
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
const DEAL_TYPES: Record<string, string> = { OTI: "OTI", MT_REAGENTS: "MICRO-TAG® Reagents", MT_SERVICES: "MICRO-TAG® Services" };
/** A deal type's name (the raw code only when it has none). */
const dealTypeName = (v: unknown) => (v == null || v === "" ? "–" : DEAL_TYPES[String(v)] ?? String(v));
const stageOrder = (k: string) => {
  const i = (STAGES as readonly string[]).indexOf(k);
  return i < 0 ? STAGES.length : i;
};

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
interface CampaignRow {
  campaign: string;
  name?: string | null;
  platform?: string;
  kind?: string;
  delivered?: number;
  opens_raw?: number;
  opens_adjusted?: number;
  clicks_raw?: number;
  clicks_adjusted?: number;
  replies_raw?: number;
  replies_adjusted?: number;
}
interface Extra {
  campaigns?: CampaignRow[];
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

/** A complete, plausible date. While a year is typed the box briefly holds 0002, 0020, 0202 before 2026; those
 * (and 5-digit years the API rejects) are never sent. */
const usableDate = (v: string) => /^\d{4}-\d{2}-\d{2}$/.test(v) && Number(v.slice(0, 4)) >= 1900 && Number(v.slice(0, 4)) <= 2100;

/** A date box the page never writes into while someone is typing (a half-typed date reads as empty, and writing
 * that back would wipe it). It reports complete dates at once, an emptied box at once, and when it loses focus
 * with a half-typed or impossible date it drops that date from the filters and marks the box. */
function DateField({
  label,
  min,
  max,
  onPick,
  onInvalid,
}: {
  label: string;
  min?: string;
  max?: string;
  onPick: (v: string) => void;
  onInvalid: (bad: boolean) => void;
}) {
  const [bad, setBadState] = useState(false);
  const setBad = (b: boolean) => {
    setBadState(b);
    onInvalid(b);
  };
  const read = (el: HTMLInputElement, final: boolean) => {
    const v = el.value;
    if (usableDate(v)) {
      setBad(false);
      onPick(v);
    } else if (!v && !el.validity.badInput) {
      setBad(false); // every part deleted: the filter goes at once
      onPick("");
    } else if (final) {
      setBad(true);
      onPick("");
    }
  };
  return (
    <label>
      {label}
      <input
        type="date"
        aria-label={label === "From" ? "From date" : "To date"}
        aria-invalid={bad || undefined}
        title={bad ? "Incomplete date: not applied" : undefined}
        style={bad ? { borderColor: "#dc2626", outline: "1px solid #dc2626" } : undefined}
        min={min}
        max={max}
        onChange={(e) => read(e.target, false)}
        // deleting the parts one by one fires no change after the first (the value stays ""), so look on each key
        onKeyUp={(e) => read(e.currentTarget, false)}
        onBlur={(e) => read(e.target, true)}
      />
    </label>
  );
}

export default function Dashboard() {
  // Filters apply as soon as they change; the page keeps the last result on screen while the next one loads.
  const [f, setF] = useState<DashboardFilters>({});
  const [resetKey, setResetKey] = useState(0);
  // date boxes holding a half-typed date (not applied): they keep Clear filters on screen so the boxes can be emptied
  const [badDates, setBadDates] = useState<{ from?: boolean; to?: boolean }>({});
  const forceRefresh = useRef(false);
  const { data, error, loading, reload } = useLoad(() => {
    const refresh = forceRefresh.current;
    forceRefresh.current = false;
    return getDashboard(f, refresh ? { refresh: true } : undefined);
  }, [JSON.stringify(f)]);
  const hardRefresh = () => {
    forceRefresh.current = true; // bypass server cache for this load only
    reload();
  };
  const set = (k: keyof DashboardFilters, v: string) => setF((x) => ({ ...x, [k]: v || undefined }));
  const range = (
    data as unknown as { data_range?: { from?: string; to?: string; events_from?: string | null; events_to?: string | null } }
  )?.data_range;
  const emailsWider = !!range?.events_from && (range.from !== range.events_from || range.to !== range.events_to);
  const campaignOptions =
    (data as unknown as { campaign_options?: { id: string; name: string; platform: string }[] })?.campaign_options ?? [];
  const active = Object.values(f).filter(Boolean).length;
  const m = data?.metrics ?? {};

  const pipeline = STAGES.map((s) => ({ name: s, deals: m.pipeline_by_stage?.[s] ?? 0 }));
  const x = (data ?? {}) as unknown as Extra;
  const campaignRows = x.campaigns ?? [];
  const campaignInfo = Object.fromEntries(campaignRows.map((c) => [c.campaign, c]));
  // delivery campaigns (sequences and blasts) by id; the name is shown, the id only when there is no name
  const campaigns = Object.entries(m.campaign_delivery ?? {}).map(([id, v]) => {
    const name = campaignInfo[id]?.name || id;
    return { id, name, short: name.length > 22 ? `${name.slice(0, 21)}…` : name, platform: campaignInfo[id]?.platform, ...v };
  });
  const otherCampaigns = campaignRows.filter((c) => !(c.campaign in (m.campaign_delivery ?? {})));
  const reversed = !!(f.date_from && f.date_to && f.date_from > f.date_to);
  const pickedCampaignMissing = !!f.campaign && !campaignOptions.some((c) => c.id === f.campaign);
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
          <span className="muted small">
            Refreshed {dt(data?.refreshed_at)}
            {data?.cached ? " · cached" : ""}
          </span>
          <button className="btn" onClick={hardRefresh} disabled={loading}>
            Refresh
          </button>
        </>
      }
    >
      <div className="toolbar filters" role="group" aria-label="Dashboard filters">
        <DateField
          label="From"
          key={`from-${resetKey}`}
          min={range?.from}
          max={f.date_to ?? range?.to}
          onPick={(v) => set("date_from", v)}
          onInvalid={(b) => setBadDates((x) => ({ ...x, from: b }))}
        />
        <DateField
          label="To"
          key={`to-${resetKey}`}
          min={f.date_from ?? range?.from}
          max={range?.to}
          onPick={(v) => set("date_to", v)}
          onInvalid={(b) => setBadDates((x) => ({ ...x, to: b }))}
        />
        <select value={f.sender ?? ""} onChange={(e) => set("sender", e.target.value)} aria-label="Sender">
          <option value="">All senders</option>
          <option value="elmar">Elmar</option>
          <option value="alexa">Alexa</option>
          <option value="amanda">Amanda</option>
        </select>
        <select value={f.channel ?? ""} onChange={(e) => set("channel", e.target.value)} aria-label="Channel">
          <option value="">All channels</option>
          <option value="apollo">Apollo</option>
          <option value="instantly">Instantly</option>
          <option value="ses">SES newsletter</option>
          <option value="zoom">Zoom webinar</option>
          <option value="outlook">Outlook email</option>
          <option value="conference">Conference</option>
          <option value="chatbot">Website chatbot</option>
        </select>
        <select value={f.tier ?? ""} onChange={(e) => set("tier", e.target.value)} aria-label="Tier">
          <option value="">All tiers</option>
          <option value="1">Tier 1</option>
          <option value="2">Tier 2</option>
          <option value="3">Tier 3</option>
        </select>
        <select value={f.deal_type ?? ""} onChange={(e) => set("deal_type", e.target.value)} aria-label="Deal type">
          <option value="">All deal types</option>
          <option value="OTI">OTI</option>
          <option value="MT_REAGENTS">MICRO-TAG® Reagents</option>
          <option value="MT_SERVICES">MICRO-TAG® Services</option>
        </select>
        <select value={f.campaign ?? ""} onChange={(e) => set("campaign", e.target.value)} aria-label="Campaign">
          <option value="">All campaigns</option>
          {pickedCampaignMissing && <option value={f.campaign}>{f.campaign} (no activity)</option>}
          {campaignOptions.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.platform})
            </option>
          ))}
        </select>
        {(active > 0 || badDates.from || badDates.to) && (
          <button
            className="btn ghost"
            type="button"
            onClick={() => {
              setF({});
              setBadDates({});
              setResetKey((k) => k + 1);
            }}
          >
            {active > 0 ? `Clear filters (${active})` : "Clear filters"}
          </button>
        )}
        {loading && data && <span className="muted small">Updating…</span>}
      </div>
      {range?.from && (
        <p className="muted small" style={{ marginTop: -8 }}>
          {emailsWider
            ? `Campaign activity runs from ${range.events_from} to ${range.events_to}; with email threads, from ${range.from} to ${range.to}.`
            : `Activity in the data runs from ${range.from} to ${range.to}.`}
          {active > 0 ? " Every number below is for the filters you picked (sender and domain health follows the Sender filter only)." : ""}
          {reversed ? ` From is after To, so the range shown is ${f.date_to} to ${f.date_from}.` : ""}
        </p>
      )}
      {(data?.errors ?? []).length > 0 && (
        <div className="notice red">
          {data?.errors?.map((e, i) => (
            <div key={i}>{String(e)}</div>
          ))}
        </div>
      )}
      <State loading={loading && !data} error={error} onRetry={reload} empty={!data} emptyText="No dashboard data yet. Go to Workflows and press Run cycle.">
        {active > 0 && m.unique_contacts === 0 && (
          <div className="notice amber">No contacts match these filters together. Remove one with the menus above, or press Clear filters.</div>
        )}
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
            {pipeline.every((p) => p.deals === 0) ? (
              <div className="muted">No deals for these filters.</div>
            ) : (
              <Bars data={pipeline} keys={["deals"]} names={{ deals: "Deals" }} />
            )}
          </Panel>
          <Panel title="Campaign delivery and engagement" note="Email sequences and newsletters. Raw counts (light) include bot and scanner opens and clicks; adjusted (dark) leave them out.">
            {campaigns.length === 0 ? (
              <div className="muted">No email campaign activity for these filters.</div>
            ) : (
              <>
                <Bars
                  data={campaigns.map((c) => ({
                    name: c.short,
                    full: `${c.name}${c.platform ? ` (${c.platform})` : ""}`,
                    opens_raw: c.opens_raw,
                    opens_adjusted: c.opens_adjusted,
                    clicks_raw: c.clicks_raw,
                    clicks_adjusted: c.clicks_adjusted,
                  }))}
                  keys={["opens_raw", "opens_adjusted", "clicks_raw", "clicks_adjusted"]}
                  colors={["#93c5fd", C2, "#99f6e4", C3]}
                  names={{ opens_raw: "Opens raw", opens_adjusted: "Opens adjusted", clicks_raw: "Clicks raw", clicks_adjusted: "Clicks adjusted" }}
                  tilt={campaigns.length > 3}
                />
                <table className="plain">
                  <thead>
                    <tr><th>Campaign</th><th>Delivered</th><th>Opens raw / adj.</th><th>Clicks raw / adj.</th><th>Replies</th></tr>
                  </thead>
                  <tbody>
                    {campaigns.map((c) => (
                      <tr key={c.id}>
                        <td title={c.id}>{c.name} <span className="muted small">{c.platform ?? ""}</span></td>
                        <td>{c.delivered}</td>
                        <td>{c.opens_raw} / {c.opens_adjusted}</td>
                        <td>{c.clicks_raw} / {c.clicks_adjusted}</td>
                        <td>{campaignInfo[c.id]?.replies_adjusted ?? "–"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            {f.campaign && otherCampaigns.length > 0 && (
              <div className="small muted" style={{ marginTop: 6 }}>
                {otherCampaigns.map((c) => c.name || c.campaign).join(", ")} is a {otherCampaigns[0].kind ?? "non-email"} campaign, so it has no
                email delivery numbers; its contacts drive every other panel{otherCampaigns[0].kind === "webinar" ? ", and the webinar panels show it" : ""}.
              </div>
            )}
          </Panel>
          <Panel title="Webinar attendance" note="People, counted once each.">
            {!m.webinar?.registrants && !m.webinar?.attendees && !m.webinar?.no_shows && !m.webinar?.qa_askers ? (
              <div className="muted">No webinar activity for these filters.</div>
            ) : (
              <Bars
                data={[
                  { name: "Registrants", n: m.webinar?.registrants ?? 0 },
                  { name: "Attendees", n: m.webinar?.attendees ?? 0 },
                  { name: "No-shows", n: m.webinar?.no_shows ?? 0 },
                  { name: "Q&A askers", n: m.webinar?.qa_askers ?? 0 },
                ]}
                keys={["n"]}
                names={{ n: "People" }}
              />
            )}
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
                    <Chip key={`tier-${k}`}>Tier {k}: {v}</Chip>
                  ))}
                  {Object.entries(countBy(prospects, "deal_type")).map(([k, v]) => (
                    <Chip key={`type-${k}`} tone="blue">{dealTypeName(k === "unknown" ? null : k)}: {v}</Chip>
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
                        <td>{dealTypeName(p.deal_type)}</td>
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
                  {Object.entries(fc?.by_stage ?? {}).sort(([a], [b]) => stageOrder(a) - stageOrder(b)).map(([k, v]) => (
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
                      <td>{l.lead?.interest ? dealTypeName(l.lead.interest) : String(l.lead?.escalation_reason ?? "–")}</td>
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
          <Panel title="Tasks" note="Follow-up and LinkedIn tasks for these contacts, by kind and status.">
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
