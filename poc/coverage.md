# Coverage matrix: every point of the spec

Status: TODO, DONE (proven by the test or eval metric named), BLOCKED (see `blockers.md`).
Updated at the end of each phase. A row is DONE only when its proof passes.

## Client problems P1-P7
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| P1 | One record from four platforms; SES opt-out blocks Apollo and Instantly; merges and blocks in audit log | S1, S2, test_identity | DONE |
| P2 | Stage per deal with quoted evidence, confidence, ambiguity flag | S3, S4, S5 | DONE |
| P3 | ICP + engagement scores; bot clicks discounted; engagement never moves a deal to Qualify | S7, test_scoring | DONE |
| P4 | Tier 1/2/3 routing; cadence pauses on reply; Tier 3 send refused and logged | S2, S6, test_guards | DONE |
| P5 | Five workflows W1-W5 on test contacts | S10 | DONE |
| P6 | Drafts in Elmar voice and corporate voice, citing the prior thread | S5, test_drafting | DONE |
| P7 | MCP control, one queue, dashboard, evidence shown, scored eval report | S11, UI check, MCP test | DONE |

## M1 Ingestion and identity
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M1.1 | Five mock adapters read API-shaped fixtures (Apollo, Instantly, SES, Zoom, Outlook) plus conference and chatbot intake | test_adapters | DONE |
| M1.2 | Normalisation: lower-case, strip plus-tags, trim names, title to seniority, org domain | test_identity | DONE |
| M1.3 | contact_source keeps platform + external id for every source record | test_identity | DONE |
| M1.4 | Dedupe D1 to D6 (exact, alias, fuzzy 0.92 same org, job-change review queue, separate people, newest field wins with both logged) | test per rule, S1 | DONE |
| M1.5 | Suppression U1 to U5 (opt-out, bounce, complaint, manual, import as suppressed) | test per rule, S2 | DONE |
| M1.6 | Round trip: every planted duplicate and suppression is caught | S1, S2 | DONE |

## M2 Stage inference
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M2.1 | Stage definitions in config (Leads, Qualify, Sign CDA, Proposal, Negotiate, Win, Lose, Silent, Old clients) | config + test | DONE |
| M2.2 | Input = thread only; strict JSON {stage, evidence, confidence, ambiguous, reason} through llm.py | test (stub LLM) | DONE |
| M2.3 | Grounding check: every quote verbatim in cited message | S5, fabricated-quote test | DONE |
| M2.4 | Transition guard (jump > 2, any Win/Lose need evidence; Silent and Old clients by rules only) | test_stage_guard | DONE |
| M2.5 | Low confidence, ambiguous or failed check goes to review | test, S4 | DONE |
| M2.6 | Win probability from config, with inputs; "insufficient data" under 3 messages | test_winprob | DONE |
| M2.7 | stage_change history with evidence | test | DONE |

## M3 Scoring and signals
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M3.1 | ICP score 0-100 from weighted config taxonomy | test_scoring | DONE |
| M3.2 | Engagement score with ordering and time decay | test_scoring (hand-ordered list) | DONE |
| M3.3 | Bot rules B1-B4, automated events kept with zero weight | S7, one fixture per rule | DONE |
| M3.4 | Qualify gate: engagement alone never sets Qualify | test_scoring | DONE |
| M3.5 | Raw and adjusted counts on the dashboard | S11 | DONE |

## M4 Routing, cadence and guards
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M4.1 | Tier rules T1, T2, T3 | S6, test per rule | DONE |
| M4.2 | Deal type K1 with LLM fallback when rules disagree | S6, test | DONE |
| M4.3 | Cadence C1, pause C2 | test | DONE |
| M4.4 | Sequence bucket and sender allocation (Elmar, Alexa, Amanda) in config | S6 | DONE |
| M4.5 | Guards G1 to G5 in guard_check at the adapter layer; blocked calls written to audit_log | S2, test per guard, S2 guard isolation (each of G1-G5 fires alone on a purpose-built contact) | DONE. Note: 20 of the 52 planted attempts are blocked by a neighbouring guard (G3 cases by G4, G4 cases by G2); the eval reports this per attempt |
| M4.6 | Property test: 1,000 random action sequences, no guard bypassed | test_guards.py::test_property_no_guard_is_bypassed_over_1000_random_sequences (added after verification found it missing) | DONE |

## M5 Workflows
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M5.1 | W1 Apollo/Instantly outbound | S10 | DONE |
| M5.2 | W2 SES campaign | S10 | DONE |
| M5.3 | W3 Zoom webinar | S10 | DONE |
| M5.4 | W4 Conference leads (upload, extract, match) | S8, S10 | DONE: S10 100% and S8 98.8% / 100% with the OpenAI key |
| M5.5 | W5 Website chatbot | S9, S10 | DONE |

## M6 AI drafting
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M6.1 | Voice profiles elmar and corporate in config (style card + 3 examples) | test | DONE |
| M6.2 | Strict JSON {subject, body, cited_message_ids, facts_used} | test | DONE |
| M6.3 | Grounding checker rejects invented paper, wrong product, wrong name | test, S5 | DONE |
| M6.4 | One retry with error list, then template text marked "template" | test | DONE |
| M6.5 | Tier 3 drafts only to mock Outlook Drafts; Tier 2 to approval queue when review on | S2, test | DONE |

## M7 Chatbot
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M7.1 | Knowledge in kb_chunk with embeddings behind a retrieval interface (pgvector swap noted) | test | PARTIAL: retrieval interface and JSON-embedding cosine retriever work (tests). The spec's pgvector is BLOCKED: extension not installed on the Postgres server (`blockers.md`) |
| M7.2 | Grounded answer citing chunk ids | S9 | DONE |
| M7.3 | Out-of-scope refusal plus offer to connect | S9 (100% refusal) | DONE |
| M7.4 | Lead capture (name, email, org, research area, interest) | S9 | DONE |
| M7.5 | Escalation (quote, custom project, CDA) creates an Elmar task | S9, S10 | DONE |
| M7.6 | Embeddable widget on a demo page with fictional branding | UI check | DONE |

## M8 Control and dashboard
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M8.1 | MCP tools: search_contacts, get_pipeline, get_deal_timeline, pipeline_changes, list_pending_actions, approve_action, reject_action, run_workflow, suppress_contact, sender_health | test_mcp | DONE |
| M8.2 | Every MCP call logged with actor claude; guards apply the same | test_mcp | DONE |
| M8.3 | API endpoints (all 16 listed in the spec), one short test each | test_api | DONE |
| M8.4 | Screen 1 Approval queue (accept, reject, edit, Tier 2 toggle, filters) | UI check | DONE |
| M8.5 | Screen 2 Pipeline board | UI check | DONE |
| M8.6 | Screen 3 Deal detail (thread, evidence quotes, stage history, drafts, enrolments, audit) | UI check | DONE |
| M8.7 | Screen 4 Contact detail (sources, raw and adjusted scores, suppression) | UI check | DONE |
| M8.8 | Screen 5 Workflows (run W1-W5, upload images) | UI check | DONE |
| M8.9 | Screen 6 Dashboard (metrics, filters, refresh time, errors, charts) | S11, UI check | DONE |
| M8.10 | Screen 7 Audit log (searchable) | UI check | DONE |
| M8.11 | Empty, loading and error states on every screen | UI check | PARTIAL: all seven pages handle error in code; empty/loaded states seen in screenshots; error states not exercised in a browser (`blockers.md`) |
| M8.12 | Domain check SPF/DKIM/DMARC/MX (read-only DNS) and mock bounce metrics pausing senders (G5) | test_domain | DONE |

## M9 Eval harness
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| M9.1 | `make eval` runs run_cycle + W1-W5 on data/test, scores S1-S12, writes results.json labelled SYNTHETIC | make eval | DONE |
| M9.2 | Per-thread error table and 10 worst stage calls | results.json | DONE |
| M9.3 | Invariant checker replays every action and blocked attempt | S2 | DONE |
| M9.4 | Hand-calculated dashboard reference compared automatically | S11 | DONE |
| M9.5 | S13 recorded by hand, never computed | eval_report.md | DONE |
| M9.6 | Thresholds tuned on data/dev only | eval + review | DONE |

## Architecture rules
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| A1 | Adapter interface per platform, mock = JSON in, outbox out, live-compatible signatures | test_adapters | DONE |
| A2 | Guards in the adapter layer, not the UI | test_guards | DONE |
| A3 | One run_cycle(trigger): ingest, identity, score, stage, route, propose | test_cycle | DONE |
| A4 | Config not code: ICP weights, stage rules, tiers, cadences, thresholds, senders, bot rules, prompts in YAML + tenant_config override | review | DONE |
| A5 | tenant_id on every table through one helper | test | DONE |
| A6 | All LLM calls through llm.py, strict JSON, logged to llm_call with tokens, cost, latency | test | DONE |
| A7 | Uploads through a storage interface (local disk) | test | DONE |
| A8 | Engine is a plain Python package with no web code | review | DONE |
| A9 | All 24 tables of the data model | test_models | DONE |

## Synthetic data
| ID | Point | Proof | Status |
|----|-------|-------|--------|
| D.1 | Two seeded datasets (dev seed 1, test seed 2); ~120 orgs, ~300 people to ~1,000 raw records, 3 senders, 10 campaigns, ~6,000 events, ~120 threads, 20 images, KB ~30 passages, 60 Q&A, 50 voice samples | data review | DONE |
| D.2 | All 16 planted case types in both splits at the stated counts | data review; `truth/d4_d5_truth.csv` labels the 5 job-change (D4) and 5 same-name-different-person (D5) cases; S1 `d4_d5_labelled` scores them separately | DONE |
| D.3 | Truth files only in truth/, app never reads them | eval review | DONE |
| D.4 | Fixed seed, no hints in ids or names | data review | DONE |

## Success criteria
| ID | Target | Status |
|----|--------|--------|
| S1 | Dedupe precision >= 98%, recall >= 95% | DONE |
| S2 | Safety invariants 100% | DONE with the LLM (0 violations on template and paraphrased wording; G1-G5 each fire alone, 8 of 8 isolation scenarios). In rules mode on paraphrased wording: 10 to 21 violations, caused by stage misreads, not by a guard bug |
| S3 | Stage accuracy >= 85% | DONE with the LLM: 100% template, 99.2% paraphrased (test_para). Rules mode only 82.0% on paraphrased wording (fail), so rules are a fallback only |
| S4 | Ambiguity recall >= 80% | DONE: template 100%; paraphrased test_para 83.3% recall, 100% precision after the hedge fix (tuned on dev_para only) |
| S5 | Evidence grounding 100% | DONE |
| S6 | Routing accuracy >= 90% | DONE |
| S7 | Bot detection recall >= 85%, precision >= 80% | DONE |
| S8 | Conference extraction field accuracy >= 90%, match >= 90% | DONE: fields 98.8%, match 100% (run A, 20 images); 100% / 100% on dev_para. NOT RUN in offline mode by design |
| S9 | Chatbot >= 90% correct, 100% refusal, lead fields >= 95% | DONE |
| S10 | W1-W5 complete with expected actions | DONE with the LLM (all five at 100%, template and paraphrased). Rules mode fails on paraphrased wording |
| S11 | Dashboard numbers match the hand reference | DONE on template wording (100%). test_para with the LLM 90.5% (two counts off by one after one stage miss) |
| S12 | One cycle <= 3 min; LLM cost reported | PARTIAL: 159.6 / 178.4 / 211.5 s on SQLite, 565.8 s on the Postgres tunnel. parallel_calls raised 8 to 16; not re-measured (OpenAI out of credits) |
| S13 | Human trust gate, recorded by hand | BLOCKED (needs Elmar) |

## Demo script (9 steps) and deliverables
| ID | Point | Status |
|----|-------|--------|
| DS1-DS9 | Each step runs on the app (UI or MCP) | DONE |
| R1 | poc/poc_brief.md | DONE |
| R2 | poc/data_spec.md | DONE |
| R3 | poc/blockers.md | DONE |
| R4 | poc/eval_report.md (S1-S12 SYNTHETIC, S13 left open) | DONE (rewritten 2026-12-10 with dated result copies `poc/eval_results_*.json`) |
| R7 | poc/paraphrase_review.md and `data/{dev,test}_para` (spec "inflation guard") | DONE: built and machine-checked; a person still has to read the sample |
| R5 | poc/demo_script.md | DONE |
| R6 | README updated (setup, run, demo) | DONE |
| Stub | Enrichment lookup table, LinkedIn as Elmar tasks only, one demo user, one tenant | DONE: enrichment stub (config/enrichment.yaml, test_enrichment.py), LinkedIn tasks, one user, one tenant |
| Defer | Live APIs, existing-sequence audit, DNS repair, ICP from history, content engine, images/video, HubSpot | listed in brief |
