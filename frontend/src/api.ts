// All backend calls live here. Shapes are the EXPECTED API (reconcile with poc/api_shapes.md).
const BASE_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
export const testDataUrl = `${BASE_URL}/api/testdata/download`;

export interface Health {
  status: string;
  app: string;
}

export const STAGES = [
  "Leads",
  "Qualify",
  "Sign CDA",
  "Proposal",
  "Negotiate",
  "Win",
  "Lose",
  "Silent",
  "Old clients",
] as const;

export interface Evidence {
  message_id?: string | null;
  quote?: string;
  text?: string;
}

export interface ActionItem {
  id: number;
  contact_id: number;
  contact_name?: string | null;
  contact_email?: string | null;
  deal_id?: number | null;
  type: string;
  tier?: number | null;
  status: string;
  reason?: string | null;
  evidence?: Evidence[] | string[];
  workflow?: string | null;
  sender_key?: string | null;
  key?: string | null;
  payload?: Record<string, unknown>;
  draft?: { subject?: string; body?: string; voice?: string; is_template?: boolean } | null;
  blocked_guard?: string | null;
  decided_by?: string | null;
  created_at?: string;
}

export interface ContactSummary {
  id: number;
  name?: string;
  first_name?: string;
  last_name?: string;
  email?: string;
  email_norm?: string;
  title?: string | null;
  organization?: string | null;
  tier?: number | null;
  deal_type?: string | null;
  status?: string;
  icp_score?: number;
  engagement_raw?: number;
  engagement_score?: number;
  sender_key?: string | null;
}

export interface ContactSource {
  platform: string;
  external_id: string;
  merge_rule?: string | null;
  merge_reason?: string | null;
  first_seen?: string | null;
}

export interface Enrolment {
  id?: number;
  bucket_key?: string | null;
  platform?: string;
  status?: string;
  paused_reason?: string | null;
  next_step_at?: string | null;
}

export interface DealSummary {
  id: number;
  contact_id?: number;
  contact_name?: string | null;
  organization?: string | null;
  deal_type?: string | null;
  tier?: number | null;
  stage: string;
  stage_confidence?: number | null;
  ambiguous?: boolean;
  win_prob?: number | null;
  in_review?: boolean;
  est_value?: number | null;
}

export interface ContactDetail extends ContactSummary {
  sources?: ContactSource[];
  merges?: { rule_id: string; merged_id?: number; score?: number; decided_by?: string }[];
  suppression?: { reason: string; source_platform?: string | null } | null;
  enrolments?: Enrolment[];
  deals?: DealSummary[];
}

export interface Message {
  message_id: string;
  sender: string;
  sent_at: string;
  direction: "inbound" | "outbound" | string;
  automated?: boolean;
  body: string;
}

export interface StageChange {
  id?: number;
  from_stage?: string | null;
  to_stage: string;
  confidence?: number;
  ambiguous?: boolean;
  method?: string;
  status?: string;
  reason?: string | null;
  evidence?: Evidence[];
  created_at?: string;
}

export interface AuditEntry {
  id: number;
  actor: string;
  entity: string;
  entity_id?: string | null;
  event: string;
  detail?: Record<string, unknown>;
  created_at?: string;
}

export interface DealDetail extends DealSummary {
  messages?: Message[];
  stage_changes?: StageChange[];
  drafts?: { id?: number; subject?: string; body?: string; voice?: string; is_template?: boolean; folder?: string }[];
  enrolments?: Enrolment[];
  audit?: AuditEntry[];
  win_prob_inputs?: Record<string, unknown>;
}

export interface WorkflowRun {
  name: string;
  status?: string;
  ran_at?: string | null;
  actions_created?: number;
  counts?: Record<string, unknown>;
  error?: string | null;
  [k: string]: unknown;
}

export interface ConferenceUploadResult {
  filename?: string;
  needs_vision_llm?: boolean;
  message?: string;
  extracted?: Record<string, unknown>;
  confidence?: Record<string, number>;
  matched_contact_id?: number | null;
}

export interface DashboardFilters {
  date_from?: string;
  date_to?: string;
  sender?: string;
  channel?: string;
  tier?: string;
  deal_type?: string;
  campaign?: string;
}

export interface DashboardResponse {
  metrics: Record<string, unknown> & {
    unique_contacts?: number;
    pipeline_by_stage?: Record<string, number>;
    campaign_delivery?: Record<
      string,
      { delivered: number; opens_raw: number; opens_adjusted: number; clicks_raw: number; clicks_adjusted: number }
    >;
    webinar?: { registrants: number; attendees: number; no_shows: number; qa_askers: number };
    chatbot?: { leads: number; escalations: number };
  };
  refreshed_at?: string;
  errors?: string[];
}

export interface SenderHealth {
  key?: string;
  sender?: string;
  name?: string;
  channel?: string;
  status?: string;
  health_status?: string;
  domains?: { domain: string; spf?: string; dkim?: string; dmarc?: string; mx?: string }[];
  volume?: number;
  bounce_rate?: number;
  complaint_rate?: number;
  reason?: string | null;
}

export interface ChatReply {
  session_id: number | null;
  in_scope?: boolean;
  answer?: string;
  text?: string;
  sources?: (string | { id?: string; source_doc?: string; text?: string })[];
  refused?: boolean;
  escalated?: boolean;
  qualified?: boolean;
}

export class ApiError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, init);
  } catch {
    throw new ApiError(`Cannot reach the API at ${BASE_URL}`);
  }
  if (!res.ok) {
    let detail = "";
    try {
      const j = (await res.json()) as { detail?: unknown };
      detail = typeof j.detail === "string" ? j.detail : j.detail ? JSON.stringify(j.detail) : "";
    } catch {
      /* ignore */
    }
    throw new ApiError(`${res.status} ${res.statusText}${detail ? `: ${detail}` : ""}`);
  }
  return res.json() as Promise<T>;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

/** Accept either a bare array or an envelope such as {items: []}. */
export function listOf<T>(x: unknown): T[] {
  if (Array.isArray(x)) return x as T[];
  if (x && typeof x === "object") {
    for (const k of ["items", "results", "data", "actions", "contacts", "deals", "entries", "senders"]) {
      const v = (x as Record<string, unknown>)[k];
      if (Array.isArray(v)) return v as T[];
    }
  }
  return [];
}

const qs = (p: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams();
  Object.entries(p).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  });
  const t = s.toString();
  return t ? `?${t}` : "";
};

export const getHealth = () => request<Health>("/api/health");
type RawAction = ActionItem & { contact?: { id: number; name?: string; email?: string } | null };
const flattenAction = (a: RawAction): ActionItem => ({
  ...a,
  contact_id: a.contact_id ?? a.contact?.id ?? 0,
  contact_name: a.contact_name ?? a.contact?.name ?? null,
  contact_email: a.contact_email ?? a.contact?.email ?? null,
});
export const getActions = async (status?: string) =>
  listOf<RawAction>(await request<unknown>(`/api/actions${qs({ status })}`)).map(flattenAction);
export const approveAction = (id: number) => request<unknown>(`/api/actions/${id}/approve`, json("POST"));
export const rejectAction = (id: number, reason?: string) =>
  request<unknown>(`/api/actions/${id}/reject`, json("POST", { reason }));
export const editAction = (id: number, patch: Record<string, unknown>) =>
  request<unknown>(`/api/actions/${id}`, json("PUT", patch));
// The API names some fields differently from the page types; these adapters are the one place that maps them.
type RawContact = ContactSummary & {
  org?: string | null;
  engagement_adjusted?: number;
  merges?: { rule?: string; rule_id?: string; merged_id?: number; score?: number; decided_by?: string }[];
  suppression?: { suppressed?: boolean; reason?: string; source_platform?: string | null; records?: { reason: string; source_platform?: string | null }[] } | null;
};
const fixContact = <T extends ContactSummary>(c: T): T => {
  const r = c as T & RawContact;
  const supp = r.suppression;
  const rec = supp?.records?.[0];
  return {
    ...c,
    organization: c.organization ?? r.org ?? null,
    engagement_score: c.engagement_score ?? r.engagement_adjusted,
    merges: r.merges?.map((m) => ({ ...m, rule_id: m.rule_id ?? m.rule ?? "?" })),
    // The API sends {suppressed, records}; the page wants a reason only when the contact really is suppressed.
    suppression: supp && (supp.suppressed ?? true) ? { reason: supp.reason ?? rec?.reason ?? "suppressed", source_platform: supp.source_platform ?? rec?.source_platform ?? null } : null,
  } as T;
};
export const getContacts = async (p: { q?: string; tier?: string; deal_type?: string; limit?: number; offset?: number }) =>
  listOf<ContactSummary>(await request<unknown>(`/api/contacts${qs(p)}`)).map(fixContact);
export const getContact = async (id: number) => fixContact(await request<ContactDetail>(`/api/contacts/${id}`));
export const getDeals = async () => listOf<DealSummary>(await request<unknown>("/api/deals"));
type RawDeal = DealDetail & {
  thread?: { messages?: Message[] };
  stage_history?: (StageChange & { at?: string })[];
  audit_trail?: (AuditEntry & { at?: string })[];
};
export const getDeal = async (id: number): Promise<DealDetail> => {
  const d = await request<RawDeal>(`/api/deals/${id}`);
  return {
    ...d,
    messages: d.messages ?? d.thread?.messages ?? [],
    stage_changes: d.stage_changes ?? (d.stage_history ?? []).map((c) => ({ ...c, created_at: c.created_at ?? c.at })),
    audit: d.audit ?? (d.audit_trail ?? []).map((a) => ({ ...a, created_at: a.created_at ?? a.at })),
  };
};
export const getWorkflowStatus = () => request<Record<string, WorkflowRun>>("/api/workflows/status");
export const getReviewSettings = () => request<{ tier1_review: boolean; tier2_review: boolean }>("/api/settings/review");
export const setTier2Review = (on: boolean) =>
  request<{ tier1_review: boolean; tier2_review: boolean }>("/api/settings/review", json("PUT", { tier2_review: on }));
export const runCycle = () => request<Record<string, unknown>>("/api/cycles", json("POST"));
export const runWorkflow = (name: string) =>
  request<WorkflowRun>(`/api/workflows/${name}/run`, json("POST", {}));
export const getDashboard = (f: DashboardFilters) =>
  request<DashboardResponse>(`/api/dashboard${qs(f as Record<string, string>)}`);
export const getSenderHealth = async () => listOf<SenderHealth>(await request<unknown>("/api/senders/health"));
export const getAudit = async (q?: string, limit = 200) =>
  listOf<AuditEntry & { at?: string }>(await request<unknown>(`/api/audit${qs({ q, limit })}`)).map((a) => ({
    ...a,
    created_at: a.created_at ?? a.at,
  }));
export interface AttemptResult {
  allowed: boolean;
  guard?: string | null;
  reason?: string;
  action_id?: number | null;
}
export const attemptAction = (email: string, type: string, sender_key: string, channel: string) =>
  request<AttemptResult>("/api/attempts", json("POST", { email, type, sender_key, channel }));
export const suppressContact = (email: string) =>
  request<unknown>("/api/suppressions", json("POST", { email, reason: "manual" }));

export async function uploadConference(file: File): Promise<ConferenceUploadResult> {
  const fd = new FormData();
  fd.append("file", file);
  return request<ConferenceUploadResult>("/api/conference/uploads", { method: "POST", body: fd });
}

export const sendChat = (session_id: number | null, text: string) =>
  request<ChatReply>("/api/chat", json("POST", { session_id, text, message: text }));
