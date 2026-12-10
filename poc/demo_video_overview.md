# Demo video: CellarisBio signal-driven CRM (proof of concept)

**Length:** about 8 minutes. **Viewer:** Elmar and the CellarisBio sales team.
**The one point the video must land:** signals from every channel and full email threads turn into the right
pipeline stage, the right tier and ready-to-approve actions, and the safety rules are never broken. All data is
synthetic: every person, organisation and domain is fictional.

The scenes follow the spec's nine-step demo. Names below are real records from the test data, so you can find them
on screen.

---

## Before you record (15 minutes)

1. **Mode.** Put `OPENAI_API_KEY` in `.env` and leave `LLM_MODE` unset, so stages, drafts, chatbot answers and card
   reading use the model. (Offline mode works for everything except the card photos in scene 5.)
2. **Fresh data.** Use an empty SQLite database (`DATABASE_URL=sqlite:////tmp/demo_video.db`), start the API and the
   web app, then in the web app: **Workflows -> Run cycle**, then Run W1, W2, W3, W5. Do not run W4; scene 5 does it
   live. With the model on, Run cycle takes about 2-3 minutes, so do this before recording.
3. **Claude.** Connect the MCP server in Claude Desktop or Claude Code (`backend/mcp_server`; the set-up lines are at the
   top of `backend/mcp_server/__main__.py`) against the same database. Ask "Are all our sending domains healthy?" once to confirm it answers.
4. **Files ready to upload:** `data/ext/test/images/a3eb6a5a6efe33ff.jpg` (Isabel Keller, an old client with a past
   thread) and `data/ext/test/images/e966e0c9bcc74232.jpg` (Chloe Winkler, a new lead).
5. **Browser:** 1440 px wide, zoom 100%, bookmarks bar hidden. Tabs: the web app, the demo website
   (`/demo-site`), Claude.
6. **Have open:** `poc/eval_report.md` for the closing scene.

---

## Scene by scene

| # | Time | Screen | Do this | Say this (voice-over) | Point at |
|---|---|---|---|---|---|
| 0 | 0:00-0:30 | Dashboard | Open the app on the Dashboard. | "Today CellarisBio's signals live in Apollo, Instantly, SES, Zoom, conference lists, the website and Outlook. This proof of concept pulls them into one place, decides what should happen next, and never breaks the safety rules. Everything you see is synthetic test data." | 294 contacts, 120 deals, webinar 35 of 60 attended, chatbot leads. The SYNTHETIC DATA badge. |
| 1 | 0:30-1:15 | Claude | Ask: **"What changed in the pipeline this week?"** then **"What is waiting for my approval?"** | "Elmar can ask in plain English. Claude reads the same system the web app uses: every stage change comes with the sentence from the email that proves it." | A stage change with its quoted evidence; the count of items waiting. |
| 2 | 1:15-2:00 | Contact detail: **Leila Szabo** | Open her from the Dashboard's prospecting table or the queue. | "Leila was in Apollo, SES, Zoom and Outlook under slightly different records. She is now one person, and each merge says which rule matched." | Merged sources (four platforms) and "Merged by rule D1 ...". ICP score and engagement, raw and bot-adjusted. |
| 3 | 2:00-2:45 | Same contact, then Audit log | Press **Stop all outreach** (this stands in for her unsubscribing in SES). Then press **Enrol in automated sequence**. Open Audit log, search `G1`. | "She opted out in one place, so every platform stops. If anything tries to contact her again, the rule refuses it and writes it down." | Enrolments stopped; red notice "Refused by G1"; the blocked entry in the audit log. |
| 4 | 2:45-3:40 | Workflows, then Approval queue | Run **W3 Zoom webinar** (already run: point at its last run). Open the queue, filter workflow W3. | "After the webinar, attendees and no-shows go to different follow-ups. Someone who asked a question, like Elena Pohl, gets a task for Elmar and a draft in his voice." | Separate attendee and no-show enrolments; Elena's task and draft ("Could OTI be combined with our existing screening data?"). |
| 5 | 3:40-4:40 | Workflows: Conference images | Upload the two card photos. | "A photo from a conference stand is read into a contact. Isabel Keller is a past client with an old thread, so instead of an automated email she gets a supervised reactivation draft for Elmar. Chloe is new, so she goes to the conference follow-up." | Extracted fields with confidence for each card; Isabel matched to an existing contact; the Tier 3 draft in the queue. |
| 6 | 4:40-5:20 | Contact detail: **Stefan Tanaka** (old client, Tier 3) | Press **Enrol in automated sequence**. | "Existing clients are Elmar's. Automated sequences are not allowed for them: the rule refuses, and the work goes to an Outlook draft instead." | "Refused by G2: Tier 3 contact ..."; the draft waiting in the queue. |
| 7 | 5:20-6:20 | Demo website | Open the chat. Click **"What is OTI?"**, then type **"How much does a project cost?"** | "This is the website assistant on a demo page. It answers only from CellarisBio's approved information. For prices it does not guess: it hands over to the team and creates a task for Elmar with the conversation." | The grounded answer; the polite hand-off; then in the queue, the new task with the transcript. |
| 8 | 6:20-7:10 | Claude, then Dashboard and Audit log | Ask: **"Approve Elmar's drafts for Proposal-stage deals."** Refresh the Dashboard, open the Audit log. | "Approvals can come from Claude too. The same safety rules apply, and every action is logged with who did it." | Executed count rising on the Dashboard; audit entries with actor `claude`. |
| 9 | 7:10-8:00 | `poc/eval_report.md` | Show the score table. | "We measured all of this against known answers on held-out test data: duplicates, safety, stages, routing, bot clicks, the chatbot and the dashboard all met their targets. These are synthetic scores. The next step is 20 to 50 real, anonymised threads, so we can measure stage accuracy on your own emails." | S1-S12 marked SYNTHETIC; S13 left blank for Elmar's review. |

---

## What each screen is, in one line (for captions)

- **Approval queue:** everything the system wants to do, waiting for a yes, an edit or a no.
- **Pipeline:** every deal by stage; an amber edge means a stage call needs a human look.
- **Deal detail:** the full thread, the evidence behind each stage, drafts and history.
- **Contact detail:** one person across every platform, their scores and whether outreach is stopped.
- **Workflows:** run each channel's follow-up and upload conference photos.
- **Dashboard:** one view across channels, with bot clicks shown separately.
- **Audit log:** every decision and action, searchable.
- **Demo website:** a fictional brand page with the chat assistant.

## Recording tips

- Record each scene as its own clip; it is easier to retake one.
- Move the mouse slowly and pause on the thing you are talking about for about two seconds.
- Do not show `.env`, terminal windows or API keys on screen.
- If a number on screen differs from this script, say the number on screen; the data is regenerated per run.
- Keep the SYNTHETIC DATA badge visible in at least the first and last scenes.

## If something goes wrong while recording

| Problem | Fix |
|---|---|
| Screens are empty | Run cycle was not run on this database: Workflows -> Run cycle. |
| Card upload says it needs a vision model | `OPENAI_API_KEY` is missing or `LLM_MODE=offline` is set. |
| Claude says it cannot find the data | The MCP server points at a different database than the web app; use the same `DATABASE_URL`. |
| "Cannot reach the API" | The API is not running, or the web app's `VITE_API_URL` points at the wrong port. |
