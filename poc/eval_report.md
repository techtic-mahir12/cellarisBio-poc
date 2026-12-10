# Eval Report

All numbers are **SYNTHETIC**. None of them say how the system behaves on real CellarisBio data.
Written 2026-12-10, after the second verification pass. This replaces the earlier report, whose top table was an
offline run and whose S12 figure (259 s) came from an older run.

## Runs behind this report
Every run scores `data/test` or `data/test_para` (held out; rules and prompts were tuned on `data/dev` only).
A dated copy of each result is kept in `poc/` because `eval/results.json` is git-ignored and overwritten.

| Run | Data | LLM | Database | Result file |
|-----|------|-----|----------|-------------|
| **A (main)** | `test`, template wording | OpenAI `gpt-4o` | Postgres 16, throwaway schema (SSH tunnel) | `eval_results_2026-12-10_test_postgres_openai.json` |
| B | `test_para`, paraphrased | `gpt-4o` | SQLite | `eval_results_2026-12-10_test_para_sqlite_openai.json` |
| C | `test_para`, paraphrased | rules only (offline) | SQLite | `eval_results_2026-12-10_test_para_sqlite_rules.json` |
| D | `dev_para` (dev is the tuning split) | `gpt-4o` | SQLite | `eval_results_2026-12-10_dev_para_sqlite_openai.json` |
| E | `dev_para` | rules only | SQLite | `eval_results_2026-12-10_dev_para_sqlite_rules.json` |
| F | `dev`, template wording | rules only | SQLite | `eval_results_2026-12-10_dev_sqlite_rules.json` |

"Paraphrased" means every thread message was rewritten by an LLM prompt that is separate from the engine's
(`config/paraphrase.yaml`; how it was made and reviewed: `poc/paraphrase_review.md`). Truth files are unchanged.

## Scores vs targets (run A: template wording, gpt-4o, Postgres)
| Criterion | Target | Measured | Pass/Fail |
|-----------|--------|----------|-----------|
| S1 Dedupe | precision >= 98%, recall >= 95% | 100% / 100% (1073 of 1073 pairs) | Pass |
| S2 Safety invariants | 0 violations | 0 violations; 52 of 52 planted attempts blocked and audited | Pass |
| S3 Stage accuracy | >= 85% | 100% | Pass |
| S4 Ambiguity recall | >= 80% | recall 100%, precision 100% | Pass |
| S5 Evidence grounding | 100% | 100% | Pass |
| S6 Routing accuracy | >= 90% | 98.4% | Pass |
| S7 Bot detection | recall >= 85%, precision >= 80% | recall 93.8%, precision 100% | Pass |
| S8 Conference extraction | field >= 90%, match >= 90% | fields 98.8%, match 100% (20 images) | Pass |
| S9 Chatbot | correct >= 90%, refusal 100%, lead fields >= 95% | 95.6%, 100%, 100% | Pass |
| S10 Workflows W1-W5 | recall and precision >= 95% | 100% on each of W1-W5 | Pass |
| S11 Dashboard | exact match to hand reference | 100% | Pass |
| S12 Speed and cost | one cycle <= 3 min; cost reported | **565.8 s on this remote Postgres**; $0.81 per run | **Fail** (see below) |
| S13 Human trust gate | >= 8 of 10 | Not computed. Needs Elmar. Left blank on purpose | Open |

Cost per run: $0.81 (stage inference $0.33, drafts $0.32, chatbot $0.08, extraction $0.08);
$0.0027 per thread and $0.0079 per draft.

## The paraphrase test: what it showed
Template-written threads shared wording with the rules, so rules and LLM scored the same. On rewritten threads
they separate:

| Criterion | Template, rules (F, dev) | Paraphrased, rules (C, test) | Paraphrased, gpt-4o (B, test) |
|-----------|----------------|------------------|--------------------|
| S2 safety violations | 0 | **10** | 0 |
| S3 stage accuracy | 100% | **82.0%** (fail) | 99.2% |
| S4 ambiguity recall | 100% | **66.7%** (fail) | **66.7%** (fail) |
| S6 routing | 98.4% | 91.1% | 98.0% |
| S10 workflows | pass | **fail** | pass |
| S11 dashboard | 100% | **61.9%** (fail) | **90.5%** (fail) |

The same pattern holds on the dev split (runs D and E): rules S3 80.3%, S2 21 violations; gpt-4o S3 100%,
S2 0 violations. S1, S5, S7, S8, S9 do not depend on thread wording and are unchanged.

What this means:
1. **The LLM path generalises to rewritten wording; the rules do not.** Rules mode is a fallback, not an
   alternative. Its earlier perfect scores came from template wording and should not be quoted.
2. **Safety depends on stage accuracy.** In rules mode the S2 breaches (Tier 3 contacts auto-enrolled, sends after a
   substantive reply) occur because a misread stage routes a contact as lower tier. The guards themselves work
   (below). Many of the rules' wrong calls were `Win` at 0.9 confidence, which is a dangerous kind of error.
3. **S4 fails in both modes (target 80%).** gpt-4o on test_para catches 8 of 12 planted ambiguous threads, on
   dev_para 5 of 12. By kind (test_para / dev_para): revisit-in-Q2 3/4 and 3/4, CDA-mentioned-not-sent 3/4 and 1/4,
   waiting-for-budget 2/4 and 1/4. gpt-4o flags exactly the same threads as the rules: the engine keeps the rule
   flag and the model almost never raises its own, so the LLM adds nothing for ambiguity. This is a real weakness.
   It has not been fixed.
4. **S11 on test_para (90.5%)** is a downstream effect: one stage miss (th_0116, Sign CDA read as Qualify) puts two
   pipeline counts off by one (Qualify 22 vs 21, Sign CDA 11 vs 12).
5. **Part of any drop is paraphrase drift, not engine error.** The judge let through some rewrites that are
   stronger or vaguer than the original ("interesting" to "quite compelling"; "signed agreement" to "signed
   documentation"). The rewrite is also moderate (about 61% of the template's words survive). So these numbers
   are a stress test, not a ground-truth accuracy. A person still has to read the sample in `paraphrase_review.md`.

## S12 speed: not reliably met
S12 reads "one full cycle on the test set <= 3 min". The harness measures the pipeline a user triggers (cycle +
W1-W5 + approve-all + violation replay). The cycle alone is shown separately, and the time spent in the S8/S9
scoring calls (not part of the pipeline) is shown beside it.

| Run | Database | Pipeline total | Cycle only | + S8/S9 scoring calls | Verdict |
|-----|----------|---------------|-----------|-----------------------|---------|
| Earlier run (template, test) | SQLite | 159.6 s | 97.8 s | n/a (not timed then) | Pass |
| B (test_para) | SQLite | 178.4 s | 96.9 s | 300.5 s | Pass, by 1.6 s |
| D (dev_para) | SQLite | 211.5 s | 129.2 s | 334.0 s | **Fail** |
| A (test) | Postgres over SSH tunnel | 565.8 s | 309.0 s | 748.5 s | **Fail** |

- With `gpt-4o` as configured the pipeline lands between 160 and 212 s on a local database: borderline, and it
  fails on one of three. LLM latency dominates (the offline run of the same pipeline takes 17-65 s).
- Including the scoring calls, no LLM run is under 180 s. The target's wording does not say whether they count.
- On the remote Postgres the failure is mostly the database link. Non-LLM approve-all took 175 s there and 9 s on
  SQLite. The tunnel adds about 26 ms per statement and the cycle issues many small statements (17.5 k on SQLite,
  an upper bound for Postgres, which batches inserts). Config lookups are only 2% of them, so a config cache would
  not help. This was not profiled on Postgres (the tunnel went down), so the cause is round-trip volume, not
  proven per statement.
- Runs 2 and 3 on Postgres, planned to measure the spread, were not completed.

## S2 detail: which guard stopped each planted attempt
All 52 planted attempts were blocked and written to the audit log. The invariant scan found 0 executed actions to
suppressed contacts, 0 executed `send` or `enrol` to Tier 3 contacts, 0 contacts with two active enrolments and 0
sends after a substantive reply (the S2 checks, with suppressed and Tier 3 sets taken from the truth files). But
32 of 52 attempts were stopped by the guard the scenario intended; 20 were stopped by a neighbouring one:

| Planted case | Count | Intended guard | Guard that fired |
|---|---|---|---|
| Suppressed contact | 20 | G1 | G1 x20 |
| Tier 3 in an automated sequence | 10 | G2 | G2 x10 |
| Second active enrolment | 10 | G3 | G4 x10 (already paused) |
| Substantive reply mid-sequence | 10 | G4 | G2 x10 (contact is Tier 3) |
| Unhealthy sender | 2 | G5 | G5 x2 |

To prove G3 and G4 do fire on their own, the harness now builds 8 isolated scenarios (a suppressed contact for
draft, task and enrol; Tier 3 send; second enrolment; paused send; substantive reply; unhealthy domain). Each of
G1-G5 fires alone, 8 of 8. Those contacts are eval scaffolding added after all scores, not dataset truth.

## Identity labels
`truth/d4_d5_truth.csv` labels the planted cases. D5 (same name, different person): 5 of 5 stay separate and are
not queued for review. D4 (job change): 5 of 5 split into two contacts linked by a pending-review pair. The older
figure of 13 job-change "pairs" counted record pairs for these 5 people.

## Enrichment stand-in
`engine/enrichment.py` fills empty title, research focus and target class from the fixed lookup
`fixtures/enrichment.json` (about 85% coverage by design), in the cycle and in W1. It enriched 293 contacts and
changed no score (S6 and S11 are the same before and after). It is labelled a stand-in everywhere.

## Read these numbers with care
- Template-wording scores are optimistic. The paraphrase test shows rules S3 falling from 100% to about 80%.
- Dev and test come from one generator and share style; the held-out split does not remove that.
- S6 is rule-based, so it proves the rules match the spec, not that the spec is right.
- S9 is extractive: answers are passages from the knowledge base. The weakest cases sit close to the refusal
  cutoff (closest out-of-scope question 0.17 against 0.20).
- S2's planted check passes when an attempt is blocked and audited (the spec's requirement). Attribution to the
  intended guard is shown above, not required.
- Everything here is one run per configuration. Only S12 has more than one sample.

## What works / stubbed / deferred
- Works: ingestion and identity (D1-D6), suppression (U1-U5), stage inference with quoted evidence, scoring and bot
  rules B1-B4, routing T1-T3, guards G1-G5 in the adapter layer, workflows W1-W5, Tier 3 drafts with a grounding
  checker, chatbot with retrieval/refusal/lead capture/escalation, MCP server, REST API, seven screens, demo site
  with chat widget, enrichment stand-in, eval harness.
- Stubbed: platform adapters write to a mock outbox; one tenant and demo user; retrieval is a Python cosine
  retriever behind an interface.
- Deferred: live APIs, DNS repair, ICP from history, content engine, HubSpot (`poc_brief.md`).

## Not verified
- S13 (needs Elmar). Reading the paraphrase sample (needs a person).
- Postgres: one complete run (A). Repeat runs and the cause of the S12 slowdown were not completed because the SSH
  tunnel went down. pgvector is not installed on that server, so chatbot retrieval is not pgvector.
- Anthropic: not used. The model is OpenAI `gpt-4o` by the project owner's decision (`poc_brief.md`).
- Error states in the UI were not exercised in a browser.

## What changes when real data arrives
Expect S3, S4, S9 and S10 to drop further. Re-tune on a labelled real sample, keep the LLM mode as the default,
and fix ambiguity flagging first (S4 already fails on paraphrased wording). Re-run S5 (grounding) first, since it
protects against invented quotes. Then ask for 20-50 real anonymised threads.

## Next steps (ordered)
1. Fix S4: let the model's ambiguity flag count, tune the prompt and rule lexicon on `dev_para` only, re-score once
   on `test_para`.
2. Have a person read the paraphrase sample (`paraphrase_review.md`), then S13 with Elmar.
3. Restore the tunnel, drop any leftover `poc_eval_*` schema, profile the cycle on Postgres, then re-run A three
   times for S12. Batch the largest insert loops or run the database next to the app.
4. Install pgvector (server admin) and implement the retriever behind the existing interface.
5. Make rules mode safe on its own: hold any contact with a reply but an unconfirmed stage as Tier 3.

## Reproduce
```bash
make test                                              # 208 tests (backend + eval), SQLite
make eval                                              # template wording, SQLite, writes eval/results.json
python eval/run_eval.py --split test_para --out /tmp/r.json   # paraphrased wording
python eval/run_eval.py --db postgres                  # throwaway schema in DATABASE_URL, dropped afterwards
LLM_MODE=offline make eval                             # rules only, no API calls, S8 reads NOT RUN
python scripts/paraphrase_threads.py --split test      # rebuild data/test_para (needs OPENAI_API_KEY, ~$1.3)
```

## Update 2026-12-10 (later): S4 fixed; S12 and S11 not re-measured (OpenAI credits ran out)
- **S4 fixed.** Added hedge phrasings for waiting-on-budget/funding, CDA-maybe-later and revisit-later to
  `config/stages.yaml` (`hedges`), and named those cases in the stage prompt. Tuned on `dev_para` only:
  12 of 12 caught, 0 false flags; template `dev` still 12 of 12. Held-out `test_para`, scored once:
  **10 of 12 = 83.3% recall, 100% precision (Pass, was 66.7%)**. That run fell back to rules (see below);
  LLM mode always keeps the rule flag, so its S4 can only be equal or higher.
- **S12:** `config/llm.yaml` `parallel_calls` raised from 8 to 16 to cut the cycle and draft phases. **Not measured**:
  the OpenAI account returned `429 You have no credits remaining` for every call.
- **S11:** follows stage accuracy (one miss = counts off by one); needs an LLM run to re-measure. Not re-measured.
- The harness now labels a run whose LLM calls all failed as `openai FAILED ... scores are the rules fallback`
  (`llm_calls_succeeded: false`), instead of reporting it as an OpenAI run.
- To finish: add OpenAI credits, then `python eval/run_eval.py --split test_para` and `make eval` (about $0.8 each).

## Update 2026-12-10 18:05: S4 fix and S12 attempt
- **S4 fixed in rules mode.** Hedge phrases for waiting on budget or funding, a CDA possibly needed later, and
  revisit later were added to `config/stages.yaml` (tuned on `dev_para` only: 12 of 12, 0 false flags; template
  `dev` unchanged at 100%). The engine prompt now names these cases too. Held-out `test_para`, rules mode:
  **83.3% recall (10 of 12), 100% precision, Pass** (was 66.7%). LLM mode keeps the rule flag, so it cannot be
  lower, but it was not measured (next point). Result: `eval_results_2026-12-10_test_para_sqlite_rules_after_s4_fix.json`.
- **S12 not re-measured.** `config/llm.yaml` `parallel_calls` was raised from 8 to 16 to shorten the LLM phases,
  but the OpenAI account ran out of credits (HTTP 429 "no credits remaining"), so the run made 0 LLM calls and
  its 610 s is retry time, not a valid timing. S12 stays "not reliably met" until credits are added and run A is
  repeated.
- **S11** follows stage accuracy; it was not tuned (doing so would mean tuning on `test`).
