# Demo script (7 minutes, test contacts, SYNTHETIC data)

Follows the nine steps of the spec ("Demo, open questions and handover"). Every number on screen comes from
the synthetic `data/test` set. The banner reads SYNTHETIC DATA. Problem codes (P1-P7) are the spec's.

**Setup (before the audience arrives).** `make dev` (API :8000, web :5173). In Claude, connect the MCP server
(`backend/mcp_server`, see `.mcp.json`). In Workflows, press Run cycle on `data/test` once, so the queue and
the pipeline are filled. Keep the Audit log tab open.

| # | Spec step | Do this | What to point at |
|---|-----------|---------|------------------|
| 1 | In Claude: "What changed in the pipeline this week?" (P2, P7) | Ask exactly that. Claude calls `pipeline_changes`, then `list_pending_actions`. | Stage changes with quoted evidence, and the actions waiting for approval. |
| 2 | Open a contact that came in from Apollo, SES and Zoom (P1) | Open a contact from the queue, a deal or the dashboard's prospecting table; pick one with three sources. | One record, three sources, the merge reasons (rule id and score). Enrichment shows as a labelled stand-in. |
| 3 | Opt that contact out in SES (P1, P4) | Contact page: "Stop all outreach" (stands in for the SES unsubscribe; the mock has no live SES), or in Claude "Stop all outreach to <email>" (`suppress_contact`). | Apollo and Instantly enrolments stopped. Press "Enrol in automated sequence": refused by G1. Audit log, search `G1`: the blocked send. |
| 4 | Run the webinar workflow (P5, P6) | Workflows: Run W3. | Attendees and no-shows land in separate sequences. A Q&A asker gets an Elmar task and a draft. |
| 5 | Upload two business-card photos (P5) | Workflows: upload two files from `data/test/images/`. | Extracted fields with per-field confidence. One card matches an existing contact with an old thread and produces a supervised reactivation draft (Tier 3, Outlook Drafts). |
| 6 | Open a Tier 3 client and try to enrol it (P4) | Contact page for a Tier 3 contact: press "Enrol in automated sequence". | Guard G2 refuses; the Tier 3 draft is in the queue for Outlook Drafts instead; the refusal is in the audit log. |
| 7 | Ask the website chatbot a product question, then a pricing question (P5) | Demo website: "What is OTI used for?" then "How much does a project cost?" | Grounded answer with the cited passage, then a polite hand-off and an Elmar task with the transcript. |
| 8 | In Claude: "Approve Elmar's drafts for Proposal-stage deals." (P7) | Ask exactly that (`list_pending_actions`, `approve_action`). | Dashboard updates; audit entries show actor `claude`; guards applied exactly as in the web app. |
| 9 | Close on the eval table, then ask for 20-50 real anonymised threads (P7) | `make eval`, or open `poc/eval_report.md`. | S1-S12 labelled SYNTHETIC, S13 left for Elmar. Say plainly: perfect synthetic scores do not predict real accuracy. |

## Notes for the presenter
- Step 3 uses the mock platforms: the SES opt-out is recorded by the app, no real SES call is made.
- Step 5 needs `OPENAI_API_KEY` (vision extraction). Without it the card upload is skipped, and S8 reads NOT RUN.
- Alexa's `cellarisbio-labs.example` domain is unhealthy in the data on purpose (G5): her items show as
  "Blocked by guard". That is the sender-health demo, not a bug.
- Screenshots from the last UI check are in `poc/screenshots/`.
