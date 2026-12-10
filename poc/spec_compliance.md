# Spec vs project, page by page

Spec: `poc/source/scope.pdf` (23 pages). Checked against the code, config, tests, API listing and the running app.
OK = built and checked. PARTIAL = built with a gap. NO = not built.

## Page by page
| Page | Content | Result |
|---|---|---|
| 1 | Summary, the one question, POC kind, outputs | OK |
| 2 | Stack row; problems P1-P4 | OK. Stack deviates: OpenAI instead of Anthropic (your choice); no pgvector |
| 3 | P5-P7; 7-step core loop | OK. Step 4 deviates: a stage call in review is shown as proposed, not held back |
| 4 | Scope "Build now" rows (13 rows) | OK, all 13 |
| 5 | Sender health, AI content, stubs, defers | OK for sender health and the 5 stubs. AI content (newsletter HTML, LinkedIn post scheduler) NO, spec calls it second wave |
| 6 | Success criteria S1-S9 | OK, all measured. S8 needs the API key (now passes) |
| 7 | S10-S13, inflation guard, architecture | OK. S13 is the human review, left blank on purpose |
| 8 | Architecture diagram, 4 design rules | OK: 6 adapters plus conference and chatbot intake, guards in the adapter layer, one `run_cycle`, config in YAML plus `tenant_config` |
| 9 | tenant_id, LLM layer, storage, libraries, tables part 1 | PARTIAL. No pgvector, no zero-retention setting. `tenant_id` on every table, LLM calls logged, storage interface, tables OK |
| 10 | Tables part 2; module list | OK. All 25 spec tables exist (26 in total, one extra) |
| 11 | M1 identity, D1-D3 | OK |
| 12 | D4-D6, U1-U5; M2 stage table | OK |
| 13 | M2 flow, win probability; M3 scoring | PARTIAL: stage in review is applied as "proposed" (see page 3) |
| 14 | B1-B4; M4 T1-T3, K1 | OK. Tier 2 now goes through Alexa (spec data assumption) |
| 15 | C1, C2; G1-G5; 1,000-sequence property test; W1 | OK. The property test was missing and was added; G5 now works per sending domain |
| 16 | W2-W5; M6 voices | OK |
| 17 | M6 grounding; M7 chatbot; MCP intro | PARTIAL: chatbot retrieval is local TF-IDF, not pgvector |
| 18 | 10 MCP tools; screens 1-5 | OK: all 10 tools and 5 screens exist; the Tier 2 review toggle now works |
| 19 | Screens 6-7; domain check; 16 endpoints; M9 harness | OK. All 16 endpoints exist and each has a test. `make eval`, per-thread table, 10 worst calls, invariant checker and `dashboard_check.xlsx` exist |
| 20 | Dataset dimensions | OK for the built-in data. Your supplied data loads about 3.5k events, not 6k |
| 21 | Planted cases, file names | OK for the built-in data (52 planted attempts, 12 ambiguous threads, 60/35/25/8 webinar). Your supplied data uses other truth file names and is only spot-checked |
| 22 | 9-step demo; open questions | OK. Steps 1 and 8 were run through the MCP tool functions, not in a live Claude client |
| 23 | Claude Code prompts; deliverables | PARTIAL: `poc_brief`, `data_spec`, `blockers`, `eval_report`, `demo_script` exist. README still says "contains no POC-specific features" |

## In the spec but missing or partial
1. pgvector for chatbot retrieval (local TF-IDF behind a retrieval interface instead; noted in `poc/blockers.md`).
2. LLM zero-retention setting (an OpenAI organisation setting; not configurable in code).
3. README not updated (setup, run, demo).
4. Stage calls in review are not held back until approved (shown as proposed, with Approve / Reject on the deal page).
6. Newsletter HTML and LinkedIn post scheduler (second wave in the spec, so expected).
7. S13 human trust gate (needs Elmar).
8. Supplied dataset: truth files other than stage and routing are not scored by `make eval`; about 3.5k of the 5k+ events load.
9. Loading, empty and error states: loaded and empty states were seen in the browser; error states were not exercised on every screen.
10. Demo steps 1 and 8 not run in a real Claude client.

## In the project but not in the spec (after the clean-up)
Removed because the spec does not ask for them: the Contacts list screen, the Safety check card, Approve / Reject for
stage calls, the Deal value box, the audit-log size picker, contacts paging, "Approve all shown", and the endpoints
`PUT /deals/{id}` and `POST /stage_changes/{id}/approve|reject`.

Kept, each tied to the spec or your request:
- Test data download button and `GET /testdata/download` (your request).
- Demo website page with the chat widget (M7, page 17).
- Contact page buttons "Enrol in automated sequence" (demo step 6) and "Stop all outreach" (U4 manual suppression from
  the UI), backed by `POST /attempts` and the existing `POST /suppressions`.
- Tier 2 review toggle on the queue, now working, backed by `GET/PUT /settings/review` (screen 1, page 18).
- Last-run status on Workflows, backed by `GET /workflows/status` (screen 5, page 18); `GET /health`.
- Engine additions that fix data problems: out-of-office replies not counted as replies, Lose and Silent as Tier 2,
  per-domain G5, dataset sender domains, `platform_preference`, placeholder deal values, parallel LLM calls,
  automatic column upgrade, `DATASET_DIR` fallback, `scripts/import_external_data.py` and `make data-ext`.
