import { useRef, ReactNode, useCallback, useEffect, useState } from "react";

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const latest = useRef(0);
  const run = useCallback(() => {
    const id = ++latest.current; // only the newest request may update the page (an older, slower one is ignored)
    setLoading(true);
    setError(null);
    fn()
      .then((d) => id === latest.current && setData(d))
      .catch((e: Error) => id === latest.current && setError(e.message))
      .finally(() => id === latest.current && setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    run();
  }, [run]);
  return { data, error, loading, reload: run };
}

export function State({
  loading,
  error,
  empty,
  emptyText = "Nothing to show yet.",
  onRetry,
  children,
}: {
  loading: boolean;
  error: string | null;
  empty?: boolean;
  emptyText?: string;
  onRetry?: () => void;
  children: ReactNode;
}) {
  if (loading) return <div className="state">Loading…</div>;
  if (error)
    return (
      <div className="state error">
        <strong>Something went wrong.</strong> {error}
        {onRetry && (
          <div>
            <button className="btn" onClick={onRetry}>
              Retry
            </button>
          </div>
        )}
      </div>
    );
  if (empty) return <div className="state">{emptyText}</div>;
  return <>{children}</>;
}

export function Chip({ children, tone = "gray", title }: { children: ReactNode; tone?: string; title?: string }) {
  return (
    <span className={`chip ${tone}`} title={title}>
      {children}
    </span>
  );
}

export const TierChip = ({ tier }: { tier?: number | null }) =>
  tier ? <Chip tone={`tier${tier}`}>Tier {tier}</Chip> : null;

const DEAL_TYPE: Record<string, string> = {
  OTI: "OTI",
  MT_REAGENTS: "MICRO-TAG® Reagents",
  MT_SERVICES: "MICRO-TAG® Services",
};

export const TypeChip = ({ t }: { t?: string | null }) =>
  t ? (
    <Chip tone="blue" title={t}>
      {DEAL_TYPE[t] ?? t}
    </Chip>
  ) : null;

export function StatusChip({ status }: { status?: string | null }) {
  if (!status) return null;
  const tone: Record<string, string> = {
    proposed: "amber",
    approved: "green",
    executed: "green",
    rejected: "red",
    blocked: "red",
    active: "green",
    suppressed: "red",
    paused: "amber",
    healthy: "green",
    unhealthy: "red",
    pass: "green",
    fail: "red",
    ok: "green",
    error: "red",
  };
  return <Chip tone={tone[status] ?? "gray"}>{status}</Chip>;
}

export const fmt = (n: unknown, d = 2) => (typeof n === "number" ? (Number.isInteger(n) ? String(n) : n.toFixed(d)) : "–");
export const pct = (n: unknown) => (typeof n === "number" ? `${Math.round(n * 100)}%` : "insufficient data");
export const dt = (s?: string | null) => (s ? s.replace("T", " ").slice(0, 16) : "–");

export function personName(c: { name?: string; first_name?: string; last_name?: string; email?: string; email_norm?: string }) {
  return c.name || `${c.first_name ?? ""} ${c.last_name ?? ""}`.trim() || c.email || c.email_norm || "Unknown";
}

export function Page({ title, sub, actions, children }: { title: string; sub?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          {sub && <p className="muted">{sub}</p>}
        </div>
        <div className="row">{actions}</div>
      </div>
      {children}
    </section>
  );
}

export function Json({ value }: { value: unknown }) {
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
}

// ---------------------------------------------------------------- plain-language labels for engine codes
export const dealTypeName = (t?: string | null) => (t ? DEAL_TYPE[t] ?? t : "");

const GUARD: Record<string, string> = {
  G1: "outreach stopped for this contact",
  G2: "Tier 3 and Elmar are supervised only",
  G3: "one active sequence per contact",
  G4: "paused sequence or recent reply",
  G5: "unhealthy sender",
};
/** "G4" -> "safety rule G4 (paused sequence or recent reply)". */
export const guardLabel = (g?: string | null) => (g ? (GUARD[g] ? `safety rule ${g} (${GUARD[g]})` : `safety rule ${g}`) : "a safety rule");

export const senderName = (k?: string | null) => (k ? k.charAt(0).toUpperCase() + k.slice(1) : "");

const PLATFORM: Record<string, string> = {
  apollo: "Apollo",
  instantly: "Instantly",
  ses: "SES",
  outlook: "Outlook",
  linkedin: "LinkedIn",
  zoom: "Zoom",
  conference: "Conference",
  chatbot: "Chatbot",
};
export const platformName = (p?: string | null) => (p ? PLATFORM[p] ?? p : "");

const CODE: Record<string, string> = {
  webinar_attended: "webinar attended",
  webinar_noshow: "webinar no-show",
  chatbot_lead: "chatbot lead",
  reply_followup: "reply follow-up",
  custom_project: "a custom project",
  opt_out: "opted out",
  ses_followup: "SES follow-up",
  conference_met: "met at a conference",
  t3_stage: "deal at a supervised stage",
  deal_stage: "deal stage",
};
const humanCode = (c: string) => CODE[c] ?? c.replace(/_/g, " ");

/** Plain words for a reason written by the engine: no snake_case codes, internal flags or raw deal-type keys. */
export function readable(text?: string | null): string {
  if (!text) return "";
  return text
    .replace(/;?\s*llm_mode=\w+/g, "")
    .replace(/\bas_of=(\S+)/g, "as of $1")
    .replace(/asked for: (quote|cda)\b/g, (_, r: string) => `asked for: ${r === "cda" ? "a CDA" : "a quote"}`)
    .replace(/ \| blocked (G\d): /g, (_, g: string) => `. Blocked by ${guardLabel(g)}: `)
    .replace(/\b(OTI|MT_REAGENTS|MT_SERVICES)\b/g, (t) => DEAL_TYPE[t] ?? t)
    .replace(/(?<![\w.@-])([a-z][a-z0-9]*(?:_[a-z][a-z0-9]*)+)(?![\w.-]*@)/g, (c) => humanCode(c));
}

/** "MT_REAGENTS|T2|Leads|alexa|apollo|conference" -> "MICRO-TAG® Reagents · Tier 2 · Leads · Alexa · Apollo · conference". */
export function bucketLabel(key?: string | null): string {
  if (!key) return "";
  const p = key.split("|");
  if (p.length !== 6 || !/^T\d$/.test(p[1])) return readable(key.replace(/\|/g, " · "));
  return [dealTypeName(p[0]), `Tier ${p[1].slice(1)}`, p[2], senderName(p[3]), platformName(p[4]), humanCode(p[5])]
    .filter(Boolean)
    .join(" · ");
}

/** What an enrolment is in: the routed sequence, or the platform campaign it was imported from. */
export function enrolmentLabel(e: { bucket_key?: string | null; platform?: string; campaign_name?: string | null }): string {
  if (e.campaign_name) return `${platformName(e.platform)} sequence “${e.campaign_name}”`;
  if (e.bucket_key?.startsWith("campaign|")) return `${platformName(e.platform)} sequence`;
  return bucketLabel(e.bucket_key) || `${platformName(e.platform)} sequence`;
}
