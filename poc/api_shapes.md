# API response shapes (SYNTHETIC POC data)

Base URL `http://localhost:8000`, every route under `/api`. JSON in, JSON out. Timestamps are ISO-8601 strings
without timezone (UTC). The code is `backend/app/services.py` + `backend/app/api/*`; this file is what the frontend
builds against.

**Errors.** `404 {"detail": "<message>"}` unknown id/workflow; `409 {"detail": "<message>"}` invalid status
transition (approve/reject/edit of an action that is not `proposed`); `422` FastAPI validation body
`{"detail": [{"loc","msg","type"}]}`. A guard that blocks an action is **not** an error: the call returns 200 and the
action has `status: "blocked"` and `blocked_guard: "G1".."G5"`.

Enumerations: tier `1|2|3`; deal_type `OTI|MT_REAGENTS|MT_SERVICES`; stages `Leads, Qualify, Sign CDA, Proposal,
Negotiate, Win, Lose, Silent, Old clients`; action.type `enrol|task|draft|linkedin_task|send|pause`; action.status
`proposed|approved|rejected|executed|blocked`; action.workflow `cycle|W1..W5|attempt`; sender keys `elmar|alexa|amanda`;
platform/channel `apollo|instantly|ses|zoom|outlook|linkedin|conference|chatbot`.

## Action object (`ActionOut`)
Returned by `GET /actions`, `POST /actions/{id}/approve|reject`, `PUT /actions/{id}`.
```
{ "id": 12, "type": "enrol", "status": "proposed", "workflow": "W1", "key": "OTI|T2|Leads|alexa|apollo|webinar_attended",
  "tier": 2, "reason": "W1: eligible contact, enrol in its bucket",
  "evidence": [ {"rule": "W1", "detail": "...", ...free keys} ],
  "payload": { "sender_key": "alexa", "channel": "apollo", ...free keys },
  "sender_key": "alexa",
  "contact": { "id": 7, "name": "Ann Lee", "email": "ann@uni.example", "tier": 2, "status": "active" },
  "deal_id": 3 | null, "blocked_guard": null | "G3", "decided_by": null | "user" | "claude" | "system",
  "created_at": "...", "executed_at": null | "...",
  "draft": null | { "id", "voice": "elmar|corporate", "subject", "body", "folder": "queue|outlook_drafts",
                    "grounding_ok": true, "is_template": false, "cited_message_ids": ["T1-m2"] },
  "error": null | "<adapter failure text>"   // only on approve responses
}
```
`key` = bucket key (enrol), task kind (`follow_up`, `qa_follow_up`, `chatbot_followup`, `escalation`), `linkedin`, or
voice (`elmar`) for drafts. Tier 3 drafts have `draft.folder == "outlook_drafts"`.

## Endpoints
| Route | Query / body | Response |
|---|---|---|
| `POST /api/cycles` | body optional `{"dataset_dir": str?, "trigger": "button"}` (default dataset: env `DATASET_DIR`, else `data/dev`) | cycle result (below) |
| `GET /api/contacts` | `q, tier, deal_type, status, stage, sender, platform, webinar_attended (bool), attended_since (ISO date), engaged (bool), limit (1-1000, 100), offset` | `[ContactRow]` |
| `GET /api/contacts/{id}` | | `ContactDetail`; 404 |
| `GET /api/deals` | `stage, deal_type, tier, in_review (bool)`; `view=pipeline` switches to the board | `[DealRow]`, or `Pipeline` when `view=pipeline` |
| `GET /api/deals/{id}` | | `DealDetail`; 404 |
| `GET /api/actions` | `status, workflow, sender, tier, type` | `[Action]` ordered by id |
| `POST /api/actions/{id}/approve` | body optional `{"actor": "user"}` | `Action` (status `executed` or `blocked`; 409 if not proposed; 404) |
| `POST /api/actions/{id}/reject` | body optional `{"actor","reason"}` | `Action` with status `rejected` (409/404) |
| `PUT /api/actions/{id}` | body `{"reason"?, "key"?, "payload"? (merged), "subject"?, "body"? (edit the linked draft)}` | `Action` (409 unless proposed) |
| `POST /api/workflows/{name}/run` | `name` = `W1..W5` or `apollo_instantly, ses_campaign, zoom_webinar, conference_leads, chatbot`; body optional `{"dataset_dir"?, "params": {}}` | workflow summary (below); 404 unknown name |
| `POST /api/conference/uploads` | multipart field `file` | `ConferenceUpload` (below) |
| `POST /api/chat` | `{"session_id": int?, "text": str}` | `{"text", "sources": ["kb_passage_id"], "in_scope": bool, "escalated": bool, "lead": {name,email,organisation,research_area,interest,...}, "session_id": int}` |
| `POST /api/suppressions` | `{"email": str, "reason": "manual", "actor": "user"}` | `{"email": norm, "suppressed": true, "reason", "contact_id": int?, "enrolments_stopped": int}` |
| `GET /api/dashboard` | `date_from, date_to (YYYY-MM-DD), sender, channel, tier, deal_type, campaign (campaign external id e.g. ses_1)` | `Dashboard` |
| `GET /api/senders/health` | | `SenderHealth` |
| `GET /api/audit` | `q` (matches actor, entity, entity_id, event, detail text), `limit` (1-2000, 200) | `[AuditRow]` newest first |
| `GET /api/health` | | `{"status": "ok", "app": "..."}` |

## Cycle result (`POST /cycles`)
```
{ "trigger": "button", "as_of": "2026-03-01", "dataset_dir": "...", "llm_mode": "offline|openai|stub",
  "counts": { "records", "events_in_bundle", "events_stored", "automated_events", "campaigns", "senders", "contacts",
              "contact_sources", "merges", "review_pairs", "suppressed_by_rules", "enrollments_persisted", "threads",
              "chat_conversations", "actions_proposed" },
  "timings": { "<phase>": seconds },      // load_bundle, campaigns, health, identity, suppression, events, enrollments,
                                           // scoring, stage, chatbot, routing, propose, health_final
  "stage_report": {...}, "routing_report": {...}, "total_seconds": 1.2, "finished_at": "..." }
```

## Workflow summary (`POST /workflows/{name}/run`)
`{"workflow": "W1", "created": 8, "duplicates_skipped": 0, "by_type": {"enrol": 3, "task": 2, "linkedin_task": 2, "draft": 1},
"action_ids": [..], "errors": [str], ...workflow-specific counts}`. Extras: W1 `scope_contacts, top_ranked[email]`; W2 `clickers`;
W3 `attendees, no_shows, qa_askers`; W4 `rows, suppressed_rows`; W5 `conversations, escalation_tasks, followup_tasks`.
Re-running a workflow creates nothing new (`duplicates_skipped`).

## ContactRow / ContactDetail
```
ContactRow: { id, name, email, title, org, status: "active|suppressed", tier, deal_type, sender_key, bucket_key,
              primary_platform, icp_score, engagement_raw, engagement_adjusted }
ContactDetail: ContactRow + { first_name, last_name, seniority, research_focus, target_class,
  sources: [{platform, external_id, first_seen, raw}],
  suppression: { suppressed: bool, records: [{reason: "opt_out|bounce|complaint|manual", source_platform, at}] },
  scores: { icp, engagement_raw, engagement_adjusted },
  event_counts: { total, automated, by_type_raw: {open: n,...}, by_type_adjusted: {...} },
  recent_events: [{id, type, platform, ts, is_automated, automated_rule: "B1..B4"|null}],   // last 20
  deals: [{id, stage, deal_type, win_prob}],
  enrolments: [Enrolment], actions: [Action without draft],
  merges: [{kept_id, merged_id, rule: "D1..D6", score, decided_by}] }
Enrolment: { id, platform, status: "active|paused|done", external_ref, bucket_id, paused_reason, next_step_at }
```

## DealRow / Pipeline / DealDetail
```
DealRow: { id, contact_id, contact_name, contact_email, tier, stage, deal_type, stage_confidence, ambiguous, in_review,
           win_prob, est_value, thread_ref, last_inbound_at }
Pipeline (GET /deals?view=pipeline[&deal_type=&tier=]):
  { stages: [9 stage names], matrix: {"<stage>": {"<deal_type>": n}}, counts: {"<stage>": n},
    board: {"<stage>": [DealRow]}, total }
DealDetail: DealRow + { win_prob_inputs: {...}, expected_close,
  thread: { thread_id, subject, messages: [{message_id, sender, sent_at, direction: "inbound|outbound", automated, body,
                                            evidence_quotes: ["verbatim quote cited by a stage change"]}] },
  stage_history: [{id, from_stage, to_stage, confidence, ambiguous, method: "llm|rule", status: "applied|review|rejected",
                   reason, evidence: [{message_id, quote}], at}],
  drafts: [{id, action_id, voice, subject, body, folder, grounding_ok, is_template, cited_message_ids}],
  enrolments: [Enrolment], actions: [Action without draft], audit_trail: [AuditRow] }
```
Highlight evidence by locating each `evidence_quotes` string inside the message `body`.

## Dashboard (`GET /dashboard`)
```
{ "metrics": {                       // S11, exactly this shape
    "unique_contacts": int,
    "pipeline_by_stage": {"Leads": n, ... all 9 stages, 0 when empty},
    "campaign_delivery": {"<campaign external id>": {delivered, opens_raw, opens_adjusted, clicks_raw, clicks_adjusted}},
    "webinar": {registrants, attendees, no_shows, qa_askers},      // distinct contacts
    "chatbot": {leads, escalations} },
  "refreshed_at": iso, "errors": [str], "filters": {applied filters},
  "prospecting": [{contact_id, name, email, org, tier, deal_type, icp_score, engagement_raw, engagement_adjusted}],
  "sender_health": SenderHealth,
  "campaigns": [{campaign, name, platform, kind, topic, delivered, opens_raw, opens_adjusted, clicks_raw, clicks_adjusted,
                 replies_raw, replies_adjusted, automated_events}],
  "webinar": {registrants, attendees, no_shows, qa_askers, attendance_rate: float|null, avg_minutes_attended: float|null},
  "chatbot": {sessions, qualified, escalated, leads: [{session_id, contact_id, qualified, escalated, lead: {...}}]},
  "tasks": {total, by_status: {}, by_kind: {}, recent: [{action_id, contact_id, kind, status, workflow, reason, contact}]},
  "pipeline_conversion": {funnel: [{stage, reached, to_next_rate: float|null}], deals, won, win_rate: float|null},
  "forecast": {expected_value, deals_used, deals_missing_value_or_prob, by_stage: {}, formula},
  "actions": {"proposed": n, "executed": n, ...} }
```
A panel that fails is returned empty and named in `errors`; the others still render. Delivery events are counted per event
(not per contact); `*_adjusted` ignores automated (bot) events. Filter semantics: `tier/sender/deal_type/channel(primary platform)`
restrict contacts, deals and their events; `date_from/date_to` restrict event time; `campaign` restricts events and the campaign
lists; `channel` also restricts event platform.

## SenderHealth (`GET /senders/health`)
```
{ "thresholds": {bounce_rate, complaint_rate}, "mode": "fixture|live", "all_healthy": bool,
  "senders": [{ key, name, channel, daily_cap, health_status: "healthy|unhealthy", paused: bool, active_enrolments: int,
                "domains": [{ domain, spf: "pass|fail", dkim, dmarc, mx, records: {spf:[..],dkim:[..],dmarc:[..],mx:[..]},
                              dkim_selector, sender, metrics: {sent_30d, bounce_rate, complaint_rate}, thresholds,
                              healthy: bool, problem: str|null }] }] }
```
In the POC exactly one domain (`cellarisbio-labs.example`) is unhealthy, which pauses sender `alexa` (G5): her sends are blocked.
Metrics are mock values (SYNTHETIC).

## ConferenceUpload (`POST /conference/uploads`)
Always HTTP 200 (never a 500 offline). Offline (no vision LLM): `{"ok": false, "stored_ref": "card.png",
"error": {"code": "needs_vision_llm", "message": "..."}}`. With an LLM: `{"ok": true, "stored_ref", "lead_id", "extracted": {...},
"matched_contact_id": int|null}`. Failure: `error.code == "extraction_failed"`. The CSV import path is workflow W4.

## AuditRow
`{ id, actor: "system|user|claude", entity, entity_id, event, detail: {...}, at }`. Events include `merge`, `blocked`,
`suppressed`, `stage_change`, `action_approved|rejected|edited|executed|blocked`, `attempt_blocked`, `workflow_run`, `cycle`,
`sender_unhealthy|sender_recovered`, `mcp_call` (actor `claude`).
