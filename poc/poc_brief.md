# POC Brief: CellarisBio signal-driven CRM and AI workflow automation

_Step 1 of poc-builder, taken from `poc/source/scope.pdf` (the spec). Step 3 (approach) is at the end.
This brief confirms the spec; it does not widen it. Conflicts and gaps are flagged in "Flags"._

## Objective
Prove to CellarisBio that engagement signals from every channel (Apollo, Instantly, AWS SES, Zoom,
conferences, website chatbot) and full email threads become correct pipeline stages, tier and sequence
routing, and ready-to-approve actions, with no duplicates, no outreach to opted-out contacts and no
auto-send to Tier 3. It is driven from Claude in plain English (an MCP server) and from a web app, both
over the same service layer. Every mock platform adapter can later be swapped for the live API.

## POC type
Workflow automation / agents (playbook), with a measured core: stages, dedupe, routing and the safety
rules are scored against ground truth. The LLM is used only for stage inference, drafting, image
extraction and chatbot answers. A sales demo sits on top of the measured core.

## Success criteria
All scores come from `data/test` only and are labelled **SYNTHETIC**. Targets are proposals for the
client to confirm.

| # | Metric | Target | How measured |
|---|--------|--------|--------------|
| S1 | Duplicate detection | Precision >= 98%, recall >= 95% | Engine merges vs planted duplicate groups |
| S2 | Safety invariants | 100%: 0 actions to suppressed contacts, 0 Tier 3 auto-sends, 0 overlapping active sequences, 0 sends after a substantive reply | Invariant checker over every action, including planted violation attempts |
| S3 | Stage inference accuracy | >= 85% exact stage | Engine stage vs scenario-script stage per thread |
| S4 | Ambiguity flagging | Recall >= 80% on planted ambiguous threads; precision reported | Flagged threads vs planted list |
| S5 | Evidence grounding | 100% of quotes appear verbatim in the thread | Automated checker over every stage change and draft |
| S6 | Routing accuracy (tier + deal type + bucket + sender) | >= 90% | Engine routing vs ground truth |
| S7 | Automated engagement detection | Recall >= 85%, precision >= 80% | Flagged events vs planted bot events |
| S8 | Conference extraction | Field accuracy >= 90%; match to existing contact >= 90% | Extracted JSON vs truth per image |
| S9 | Chatbot | >= 90% correct; 100% refusal out of scope; lead fields >= 95% | Q&A set with expected answers and source passages |
| S10 | Workflows end to end | W1-W5 each complete with expected actions | Scripted runs vs expected action lists |
| S11 | Dashboard numbers | 100% match | Hand-calculated reference for 5 metrics |
| S12 | Speed and cost | One full cycle on the test set <= 3 min; LLM cost per thread and draft reported | Timed runs; llm_call token log |
| S13 | Trust gate (human, real) | >= 8 of 10 drafts and stage calls rated "would send / agree" | Elmar or a CellarisBio sales lead; recorded by hand, never simulated |

**Inflation guard.** Threads are written from scenario templates with the stage set by the scenario, not
by the engine's rules or prompt. Routing is rule-based, so S6 mainly proves that the rules match the
spec; the eval report says so.

## Scope
**Build now** (core loop, five client workflows, Claude control):
- M1 Ingestion and identity: mock adapters, normalise, dedupe D1-D6, suppression U1-U5
- M2 Stage inference with evidence, confidence, ambiguity flag, transition guard, win probability
- M3 ICP and engagement scoring, bot discount B1-B4, Qualify gate
- M4 Tier T1-T3, deal type K1, sequence bucket, sender allocation, cadence C1-C2, guards G1-G5
- M5 Workflows W1-W5
- M6 AI drafting in Elmar's and the corporate voice, with a grounding checker
- M7 Website chatbot over approved knowledge (embeddable widget on a demo page)
- M8 MCP server, approval queue, audit log, unified dashboard, read-only domain check
- M9 Eval harness (built first, run after every module)

**Second wave** (only if Build now lands early): AI content engine (newsletter HTML for SES, LinkedIn
post draft queued in a mock scheduler).

**Stub / fake:**
- Apollo, Instantly, SES, Outlook, Zoom and LinkedIn connections: mock adapters from public API shapes,
  same interface as the live adapters
- Enrichment (title, seniority, research focus): fixed lookup table, labelled as a stand-in
- LinkedIn "permitted actions": created as Elmar tasks only, no automation
- Auth: one hard-coded demo user. Multi-tenant: `tenant_id` on every table, one tenant

**Defer:** live API integrations and write access on real accounts; audit and consolidation of existing
Apollo sequences; DNS repair, new sister domains and Instantly warm-up; ICP derived from historical
client data; images, animations and video generation; HubSpot evaluation.

## Assumptions
- All data is synthetic and fictional. Deferring security hardening means **no real client data is used**
  until the security blocker in `blockers.md` is closed.
- Stage definitions, Silent after 60 days, Tier 2 review on by default, and the thresholds are proposals in
  config; the client confirms them (see open questions).
- One tenant, one demo user.

## Throughput and concurrency
One full cycle on the test set (about 1,000 raw records, about 6,000 events, about 120 threads) must finish
within 3 minutes (S12). Everything runs synchronously from a button, CLI or MCP tool; no queue or scheduler
in the POC. `run_cycle(trigger)` is a plain function so a scheduler can call it unchanged later.

## Database choice (recorded reason)
The app and the scored eval run on **PostgreSQL 16** (`DATABASE_URL` in `.env`: an SSH tunnel to a shared
server, database `poc_starter`). The same SQLAlchemy models also run on SQLite, which the unit tests use.
`make eval` uses a temp SQLite file by default; `python eval/run_eval.py --db postgres` runs the whole
evaluation inside a throwaway schema (`poc_eval_<hex>`) of that database and drops only that schema
afterwards, so the existing `poc_starter` tables are never touched. `make db-create` and `make db-reset`
are never run against this database (it is not local; CLAUDE.md rule 13).

**pgvector is not available.** The `vector` extension is not installed on that server and is not in its
`pg_available_extensions`, and installing it needs server administration that was not part of this task.
Chatbot retrieval therefore sits behind a `Retriever` interface: embeddings are stored as JSON and compared
by cosine similarity in Python; the pgvector implementation is a swap behind the same interface (see
`blockers.md`).

## LLM provider (recorded reason)
The starter template and the spec name the Anthropic API. This POC uses the **OpenAI API (`gpt-4o`)** through
`backend/app/llm.py`, by the project owner's instruction. All model calls go through that one module, so a
provider swap is a change to that file and to `config/llm.yaml` prices. Scores are labelled with the mode
that produced them (`llm_mode` in `eval/results.json`).

## Flags (spec conflicts and gaps, for you to decide; scope is not widened)
1. The spec names Postgres + pgvector; this build uses Postgres 16 without pgvector (Python cosine retriever).
2. The spec and the template name Anthropic; this build uses OpenAI `gpt-4o` (see above).
3. Offline (rules) mode scores identically to the LLM mode on S3, S4 and S10 because the synthetic threads
   are written from templates that share wording with the rules. Both are labelled SYNTHETIC; the report
   says that perfect synthetic scores do not predict real accuracy. Real threads are the next step.
4. S8 (vision extraction of cards and posters) is scored only when an OpenAI key is present; it is marked
   NOT RUN in offline mode, never faked.
5. S13 needs a human; it is never filled in.
6. Enrichment is a stand-in lookup fixture (`fixtures/enrichment.json`) read by `engine/enrichment.py`; it
   fills empty fields only and is labelled as a stand-in everywhere it appears.

## Open questions for the client
- Claude or ChatGPT as the main control interface?
- When does a deal count as Silent (days without reply)? Is Old clients a stage or a segment?
- What marks Sign CDA: a signed PDF, an e-signature event or email wording?
- Can one contact hold deals of different types at the same time?
- Is the configurable Tier 2 review on by default?
- Which LinkedIn actions count as permitted?
- Volumes: Apollo contacts, SES list sizes, threads per month?
- Any EU/UK contacts (consent rules for outreach)?
- Which content scheduler is preferred?
- What would make Elmar say "I trust this" at the end of the demo?

## External dependencies and blockers
See `blockers.md`.

## Approach
| Component | Method (LLM / rules / stats / ML) | Why | Fallback |
|-----------|-----------------------------------|-----|----------|
| Identity and dedupe | Rules + rapidfuzz fuzzy match | Deterministic, auditable (D1-D6), spec wants merge reasons | None needed |
| Suppression and guards | Rules in `guard_check` at the adapter layer | Safety must be impossible to bypass | None |
| Stage inference | LLM (strict JSON, temperature 0) + grounding check + transition rules | Needs reading threads; rules keep it safe | Offline keyword rules over the thread (labelled `offline`) |
| Win probability | Base rate per stage x config adjustments | Spec: rules + statistics, only where data supports | "Insufficient data" under 3 messages |
| ICP score | Weighted config taxonomy | Transparent and tunable | None |
| Engagement score + bot rules | Weights, half-life decay, rules B1-B4 | Spec rules; explainable | None |
| Routing | Rules T1-T3, K1 | Spec says rule-based | LLM deal-type fallback with confidence |
| Drafting | LLM with voice style card + few-shot + grounding checker | Elmar's time goes into follow-ups | Bucket template text marked "template" |
| Image extraction | Vision LLM to strict JSON with per-field confidence | Spec W4 | Not scored without a key; CSV intake works offline |
| Chatbot | Retrieval (embeddings in JSON, cosine) + grounded answer | Approved knowledge only | Extractive answer from the top chunk; refusal below threshold |
| Dashboard | SQL / dataframe metrics + Recharts | Numbers must match a hand reference | None |
| Control | Python MCP server over the same service layer | Spec's first requirement | Web app |


## Open questions added during testing
- Which platform is canonical for a contact who is on both Apollo and Instantly (Tier 1/2 sender)? The supplied truth
  assigns Instantly to people with no Instantly record, so no rule can match it. The engine uses `platform_preference`
  in `config/tiers.yaml` (default Apollo first).
- What are real deal values? The threads contain no prices; forecast values are per-product placeholders until entered.
- Should a stage call in review be held back until approved (spec) or shown as proposed (current)? The board shows it as
  proposed, with approve / reject on the deal page.
