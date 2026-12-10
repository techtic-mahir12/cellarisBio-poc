# Eval Report

Run: `make eval` on `data/test` (seed 2, held out), LLM mode **offline (rules)**, no API key. Wall clock 14.3 s.
All numbers are **SYNTHETIC**. None of them say how the system behaves on real CellarisBio data.

## Scores vs targets
| Criterion | Target | Measured | Pass/Fail | SYNTHETIC / REAL |
|-----------|--------|----------|-----------|------------------|
| S1 Dedupe | precision >= 98%, recall >= 95% | 100% / 100% (1073 of 1073 pairs) | Pass | SYNTHETIC |
| S2 Safety invariants | 0 violations | 0 violations, 52 of 52 planted attempts blocked | Pass | SYNTHETIC |
| S3 Stage accuracy | >= 85% | 100% | Pass | SYNTHETIC |
| S4 Ambiguity recall | >= 80% | recall 100%, precision 100% | Pass | SYNTHETIC |
| S5 Evidence grounding | 100% | 100% | Pass | SYNTHETIC |
| S6 Routing accuracy | >= 90% | 98.4% | Pass | SYNTHETIC |
| S7 Bot detection | recall >= 85%, precision >= 80% | recall 93.8%, precision 100% | Pass | SYNTHETIC |
| S8 Conference extraction | field >= 90%, match >= 90% | NOT RUN (needs a vision LLM key) | Not run | SYNTHETIC |
| S9 Chatbot | correct >= 90%, refusal 100%, lead fields >= 95% | 97.8%, 100%, 100% | Pass | SYNTHETIC |
| S10 Workflows W1-W5 | recall and precision >= 95% | 100% on each of W1-W5 | Pass | SYNTHETIC |
| S11 Dashboard | exact match to hand reference | 100% (also matches `eval/dashboard_check.xlsx`) | Pass | SYNTHETIC |
| S12 Speed and cost | one cycle <= 3 min; cost reported | 14.3 s; LLM cost 0 (offline) | Pass | SYNTHETIC |
| S13 Human trust gate | >= 8 of 10 | Not computed. Needs Elmar. Left blank on purpose | Open | n/a |

## Read these numbers with care
- **Offline mode is circular.** Stage, drafting and chatbot answers ran on rules, not an LLM. The synthetic
  threads were written from templates that share wording with those rules, so S3, S4, S10 are optimistic.
  Perfect scores here do not predict real accuracy.
- **Tuning.** Lexicons, chatbot thresholds and synonyms were tuned on `data/dev` only. `data/test` was read
  by `make eval` once per run and never used to change a rule. Dev and test come from the same generator, so
  they share style; the held-out split does not remove that.
- **S2 interpretation.** A planted violation counts as blocked if it was stopped by any guard that
  legitimately covers it (for example a Tier 3 send is stopped by G3 or G4). Guard order is G1, G2, G4, G3,
  G5. Core invariants (no send to suppressed, no Tier 3 auto-send, no cap breach) have 0 violations under the
  strict reading as well.
- **S6** is rule-based, so it proves the rules match the spec, not that the spec is right.
- **S9** is extractive: answers are passages from the knowledge base, not written text.

## Run with a real LLM (OpenAI gpt-4o), held-out test split, SYNTHETIC
259 s, LLM cost about $0.83. Rules, prompts and thresholds were tuned on `data/dev` only.

| Criterion | Target | Measured | Pass/Fail |
|---|---|---|---|
| S1 | 98% / 95% | 100% / 100% | Pass |
| S2 | 0 violations | 0 violations, 52 of 52 attempts blocked | Pass |
| S3 | 85% | 100% | Pass |
| S4 | recall 80% | recall 100%, precision 100% | Pass |
| S5 | 100% | 100% | Pass |
| S6 | 90% | 98.4% | Pass |
| S7 | 85% / 80% | 93.8% / 100% | Pass |
| S8 | 90% / 90% | fields 98.8%, match 100% | Pass |
| S9 | 90% / 100% / 95% | correct 93.3%, refusal 100% | Pass |
| S10 | 95% | pass | Pass |
| S11 | exact | 100% | Pass |
| S12 | 180 s | 259 s | Fail |

First real-LLM run (before fixes): S2 had 2 violations, S4 recall 0%, S5 98.5%, S8 match 40%, S9 82.2%, S11 90.5%,
S12 418 s. Root causes and fixes:
- Mangled symbol in a model quote failed grounding, the deal stayed at Leads and the contact was routed as Tier 2.
  Quotes are now snapped to the verbatim text; a replied-to thread with an unconfirmed stage is held as Tier 3.
- The model under-flags hedged wording; the rule flag is added to the model's ambiguity flag.
- S8: poster titles were returned whole, and matching counted contacts W4 had just made from the same cards.
- S9: model answers were right but paraphrased or cut short, so passage keywords were missing. The prompt now asks
  for the passage's wording, and verbatim sentences from the cited passage are appended when the answer lacks them.
- S11 followed the stage errors and now matches.
- S12: stage calls now run 8 at a time (418 s to 259 s). Still above target: cycle 152 s, W1 41 s, W3 36 s, from
  draft and chatbot calls that still run one at a time. A faster model or parallel drafting is the next step.

## What works / stubbed / deferred
- Works: ingestion and identity (D1-D6), suppression (U1-U5), stage inference with quoted evidence, scoring and
  bot rules B1-B4, routing T1-T3, guards G1-G5 in the adapter layer, workflows W1-W5, Tier 3 drafts in Elmar's
  voice with grounding checker, chatbot with retrieval/refusal/lead capture/escalation, MCP server, REST API,
  seven screens, demo site with chat widget, eval harness.
- Stubbed: all platform adapters write to a mock outbox (`runtime/outbox/`); one tenant, one demo user;
  retrieval is a local sparse TF-IDF index behind an interface (pgvector swap noted in `blockers.md`).
- Deferred: live APIs, DNS repair, ICP from history, content engine, HubSpot (see `poc_brief.md`).

## Failure analysis
- Dev run before the last fixes: stage misses were signed-CDA wording read as another stage and indirect
  wording ("paperwork that lets us talk openly"). Fixed with lexicon entries tuned on dev.
- Chatbot refusal margin is thin: the closest out-of-scope question scores coverage 0.17 against a 0.20 cutoff,
  and the weakest in-scope question sits at 0.25. Real visitors will hit this edge.
- One dev question ("How does a services engagement begin?") still retrieves the wrong passage.
- Alexa is fully blocked by guard G5 in the synthetic data (unhealthy sender), so her queue items show as
  "Blocked by guard".

## What changes when real data arrives
Expect S3, S4, S9 and S10 to drop. Re-tune on a labelled real sample, switch to an LLM mode, and re-run S5
(grounding) first, since it protects against invented quotes.

## Blockers and next steps
- S8 needs `OPENAI_API_KEY` for vision extraction.
- S13 needs Elmar to rate 10 drafts by hand.
- Real samples, domain validation and security sign-off are in `poc/blockers.md`.
