# Blockers

Things that cannot be done without the client or a third party, and what is done instead.
Last reviewed: 2026-12-10, after the second verification pass.

## Resolved since the first version
| Was a blocker | Now |
|---------------|-----|
| No `OPENAI_API_KEY` | Key is in `.env`. Stage inference, drafting, chatbot answers and S8 vision extraction run on `gpt-4o`. S8 is scored (see `eval_report.md`). |
| No Postgres credentials | `DATABASE_URL` points at Postgres 16 (SSH tunnel, database `poc_starter`). The eval runs there in a throwaway schema. |
| Enrichment stub missing | `config/enrichment.yaml`, `backend/app/engine/enrichment.py`, `fixtures/enrichment.json`, used by the cycle and by W1. |

## Open
| Blocker | Why it matters | Owner | Status |
|---------|----------------|-------|--------|
| pgvector is not available on the Postgres server | Spec asks for pgvector retrieval for the chatbot. The `vector` extension is not installed and not in `pg_available_extensions`; installing it needs server administration. | Techtic (DB admin): install `postgresql-16-pgvector`, then `CREATE EXTENSION vector` in `poc_starter` | Open. `Retriever` interface with JSON embeddings + cosine in Python is in place; the pgvector implementation swaps in behind it. Not written yet because it cannot be tested here. |
| LLM provider differs from the spec and the template (OpenAI, not Anthropic) | Spec and `CLAUDE.md` name the Anthropic API. | Project owner | Decided: stay on OpenAI `gpt-4o`. Recorded in `poc_brief.md`. A swap is confined to `backend/app/llm.py` and `config/llm.yaml`. |
| S13 trust gate needs a human reviewer | 8 of 10 drafts and stage calls rated by Elmar or a sales lead; never simulated. | CellarisBio (Elmar) | Open. Left blank in the eval report. |
| Stage definitions, Silent window, Sign CDA marker, Tier 2 review default | Spec marks them "client to confirm". | CellarisBio | Open. Proposals in `config/`. |
| Real email threads and anonymised data | Needed to score stage inference for real (20-50 threads). S3, S4 and S10 score the same in rules and LLM mode on synthetic data, which shows the data is too template-driven to separate them. | CellarisBio | Open. No real client data is used. |
| Paraphrased synthetic threads (spec "inflation guard") | Threads written with a different prompt from the engine would let rules and LLM modes diverge. Needs an LLM paraphrasing step plus a review of the output. | Techtic | Not started. Optional until real threads arrive. |
| Error states on every screen | Spec asks for empty, loading and error states. Error handling exists in all seven pages; the error states were not exercised in a browser. | Techtic | Open (UI check with Playwright). |
| Live API access (Apollo, Instantly, SES, Outlook, Zoom, LinkedIn) and deliverability work | Integration work, not proof. | CellarisBio + Techtic | Deferred by the spec. |
| Security and legal sign-off (consent rules for EU/UK contacts) | No real contacts until closed. | CellarisBio | Open. |

## Operational notes
- The Postgres server is shared with other projects (14 databases). Only `poc_starter` belongs to this POC.
  The eval creates and drops its own schema inside it; `make db-create` and `make db-reset` must not be run.
- `.env` holds a live API key and database credentials. It is git-ignored; rotate the key if it was shared.
