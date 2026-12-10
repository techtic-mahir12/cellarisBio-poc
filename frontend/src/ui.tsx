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
