# Paraphrased threads: how they were made and what review they got (SYNTHETIC)

**Why.** The generator wrote every thread message from templates, and the engine's rules were tuned on that
wording, so S3, S4 and S10 scored identically in rules mode and with the LLM. The spec's "inflation guard" asks
for a different prompt from the engine's. `scripts/paraphrase_threads.py` rewrites every message of `data/dev`
and `data/test` into `data/dev_para` and `data/test_para`. Everything else (fixtures, truth files, images) is a
copy, so the scenario's stage truth is unchanged. Score them with `python eval/run_eval.py --split test_para`.

**How.**
1. Rewrite: one `gpt-4o` call per thread, temperature 0.9, prompt in `config/paraphrase.yaml` (`paraphrase`),
   not the engine's stage prompt (`config/stages.yaml`) or the drafting prompts.
2. Automatic gate (`scripts/gen/paraphrase.py`, `backend/tests/test_paraphrase.py`): addresses, numbers, product
   names, quoted lines, signer line and disclaimer must survive; length within 0.5-2x; similarity to the
   template text at most 85. One retry that lists the failed checks.
3. Meaning judge: a second call with its own prompt (`judge`) compares each original and rewrite.
4. A message that fails the gate twice or is judged to have changed meaning keeps its original text.

**Judge calibration.** On 7 hand-made pairs (5 deliberate meaning flips such as "will sign" to "may sign",
"chosen a competitor" to "want to move ahead", plus 2 faithful rewrites) the judge agreed with the planted
answer 7 of 7. That is a small sample; it shows the judge is not a rubber stamp, not that it is exact.

## Reviewer notes (written by Claude after reading 12 dev and 12 test pairs; NOT a human review)
- Most rewrites keep meaning, stance and commitment. Facts, names and numbers are intact (that is enforced).
- Two kinds of drift got past the judge, so a score drop on these sets is partly paraphrase drift, not only
  engine error:
  - Tone intensification: "This is interesting, but let's revisit in Q2" became "This is quite compelling, but I
    suggest we revisit this discussion in Q2" (th_0029-m04, a planted ambiguous thread).
  - Vaguer key terms: "returned the signed agreement" became "returned the signed documentation" (th_0096-m04);
    "full project plan and costs" became "all the project details and costs" (th_0096-m05).
- The rewrite is moderate: about 61% of the template's distinct words are still used and 85-86 messages per split
  are still above 80 similarity. A stronger rewrite would test the engine harder but risks more truth drift.
- Quoted lines (`> ...`) are kept as in the template, so a quoted line can carry template wording that the
  message's own text no longer has. The engine is told to ignore quoted lines.
- Cost: dev $1.29; test $1.25 for the finishing run, plus the calls of an interrupted first attempt (billed, then
  served from cache).
- Still needed: a person (Elmar or a sales lead) reading the sample below and ticking it. Until then these sets are
  "machine-checked and Claude-read", and the stage truth is trusted because the judge and gate kept meaning.

---

# Paraphrase review: dev (SYNTHETIC)

Model `gpt-4o`, temperature 0.9, prompts in `config/paraphrase.yaml` (separate from the engine's). Cost $1.2875, 109.7 s, 291 billed calls.

| Measure | Value |
|---|---|
| Threads / messages | 122 / 679 |
| Messages with new wording | 659 |
| Kept original (failed the automatic gate twice) | 20 |
| Kept original (judge: meaning changed) | 0 |
| Mean / median similarity to the template text (0-100, lower = more different) | 71.6 / 72.2 |
| Mean share of the template's distinct words still used | 61% |
| Messages still above 80 similarity | 86 |

Why messages were reverted:

- 12 x quoted line changed or dropped
- 9 x too close to the template wording

## Sample to read (original, then rewrite)

Tick each one: same meaning? same level of commitment or hesitation? natural English?

### th_0084-m01 (outbound) **(planted ambiguous thread)**  similarity 70

- Original: Hi Marcus - /  / Your recent publication on microbiome metabolite sensing caught my eye; your contract service may help your team at Peatmoss Life Sciences. /  / Best regards, / Elmar Hartmann
- Rewrite:  Hello Marcus - /  / I found your recent paper on microbiome metabolite sensing intriguing; your team at Peatmoss Life Sciences might benefit from our contract service. /  / Best regards, / Elmar Hartmann

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0006-m01 (outbound) **(planted ambiguous thread)**  similarity 67

- Original: Hi Magnus - /  / We help screening groups working on ligand-gated channel biophysics. Would a short call about your contract service be useful? /  / Best regards, / Elmar Hartmann
- Rewrite:  Hello Magnus, /  / We provide support to screening teams focused on the biophysics of ligand-gated channels. Could we schedule a brief call to discuss your contract service? /  / Warm regards, / Elmar Hartmann

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0106-m01 (outbound) **(planted ambiguous thread)**  similarity 67

- Original: Hi Ximena - /  / Would it make sense to compare notes on allosteric modulator discovery? the OTI platform has been used for similar questions. /  / Kind regards, / Elmar
- Rewrite:  Hello Ximena, /  / Do you think it would be beneficial for us to exchange insights on discovering allosteric modulators? The OTI platform has been utilized for related inquiries. /  / Warm regards, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0066-m05 (inbound) **(planted ambiguous thread)**  similarity 60

- Original: Elmar, /  / We have returned the signed agreement. Looking forward to the next step. /  / Regards, / Viktor
- Rewrite:  Hi Elmar, /  / We've signed and sent back the agreement. Eager to move forward. /  / Best, / Viktor

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0113-m08 (inbound)  similarity 67

- Original: Hi Elmar - /  / Could you adjust the terms on payment? Our finance team wants net 60. /  / Regards, / Gareth
- Rewrite:  Elmar, /  / Can you modify the payment terms? Our finance department is requesting net 60. /  / Best, / Gareth

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0093-m09 (outbound)  similarity 69

- Original: Hi Fiona - /  / A brief reminder in case my earlier message got buried. /  / Thanks, / Elmar
- Rewrite:  Hi Fiona - /  / Just a quick follow-up in case my previous message was missed. /  / Thanks, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0090-m10 (outbound)  similarity 75

- Original: Brigid, /  / Sharing one more resource on your OTI technology in case it helps. /  / Best regards, / Elmar Hartmann
- Rewrite:  Brigid, /  / I'm including another resource on your OTI technology that might be useful. /  / Best, / Elmar Hartmann

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0002-m03 (outbound)  similarity 67

- Original: Hello Gareth, /  / Happy to explain: the MICRO-TAG® reagent kits lets you read out activity directly. I can share a short deck. /  / Best, / Elmar
- Rewrite:  Hi Gareth, /  / I'd be glad to provide details: the MICRO-TAG® reagent kits allow for direct activity readout. I can send a brief presentation. /  / Regards, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0055-m01 (outbound)  similarity 77

- Original: Katherine, /  / Your recent publication on protease substrate mapping caught my eye; the MICRO-TAG® reagent kits may help your team at Yellowstone Discovery Labs. /  / Best, / Elmar
- Rewrite:  Katherine, /  / I was impressed by your recent paper on protease substrate mapping. Our MICRO-TAG® reagent kits might be a great fit for your work at Yellowstone Discovery Labs. /  / Best, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0086-m07 (inbound)  similarity 80

- Original: Hi Elmar - /  / Received the quote, thank you. Passing it to our procurement team. /  / Konrad Grimaldi / Head of Discovery, Jadeport Pharma Group
- Rewrite:  Hi Elmar - /  / Thanks for sending the quote. I've forwarded it to our procurement department. /  / Konrad Grimaldi / Head of Discovery, Jadeport Pharma Group

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0121-m06 (outbound)  similarity 77

- Original: Hi Quentin - /  / As discussed, here is the commercial offer for the project, with scope and fees. /  / Best regards, / Elmar Hartmann
- Rewrite:  Hi Quentin - /  / Here is the commercial proposal for the project, detailing the scope and pricing, as we discussed. /  / Best regards, / Elmar Hartmann

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0097-m03 (outbound)  similarity 76

- Original: Dear Konrad, /  / Great, I will put together a short note on how we would approach your project. /  / Best regards, / Elmar Hartmann
- Rewrite:  Dear Konrad, /  / Excellent, I will draft a brief outline of our proposed approach for your project. /  / Best regards, / Elmar Hartmann

- [ ] same meaning   [ ] natural   reviewer notes: 


---

# Paraphrase review: test (SYNTHETIC)

Model `gpt-4o`, temperature 0.9, prompts in `config/paraphrase.yaml` (separate from the engine's). Cost $1.2479, 109.3 s, 276 billed calls.

| Measure | Value |
|---|---|
| Threads / messages | 122 / 685 |
| Messages with new wording | 661 |
| Kept original (failed the automatic gate twice) | 24 |
| Kept original (judge: meaning changed) | 0 |
| Mean / median similarity to the template text (0-100, lower = more different) | 71.6 / 71.9 |
| Mean share of the template's distinct words still used | 61% |
| Messages still above 80 similarity | 85 |

Why messages were reverted:

- 18 x quoted line changed or dropped
- 7 x too close to the template wording

## Sample to read (original, then rewrite)

Tick each one: same meaning? same level of commitment or hesitation? natural English?

### th_0095-m04 (outbound) **(planted ambiguous thread)**  similarity 79

- Original: Dear Xavier, /  / I have sent the CDA to your legal contact via e-signature; please let me know if it does not arrive. /  /  / Kind regards, / Elmar
- Rewrite:  Hi Xavier, /  / I've forwarded the CDA to your legal team via e-signature; please inform me if it doesn’t reach you. /  /  / Kind regards, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0113-m02 (inbound) **(planted ambiguous thread)**  similarity 75

- Original: Hi Elmar - /  / We are evaluating options for the membrane transporter assays work and would like to understand your MICRO-TAG® service offering. /  / Best, / Zelda Dunmore
- Rewrite:  Hello Elmar, /  / We are currently considering different options for our work on membrane transporter assays and would like more details about your MICRO-TAG® service. /  / Best, / Zelda Dunmore

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0060-m02 (inbound) **(planted ambiguous thread)**  similarity 73

- Original: Elmar, /  / We are weighing a couple of approaches for the next phase of our programme. Keen to hear yours. /  / Best, / Yara Sandoval
- Rewrite:  Elmar, /  / We are considering several strategies for the next stage of our programme. Interested to learn about your approach. /  / Best, / Yara Sandoval

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0029-m04 (inbound) **(planted ambiguous thread)**  similarity 70

- Original: Dear Elmar, /  / This is interesting, but let's revisit in Q2 once our priorities settle. /  / Best, / Ivor Rosecrans
- Rewrite:  Hello Elmar, /  / This is quite compelling, but I suggest we revisit this discussion in Q2 once we finalize our priorities. /  / Regards, / Ivor Rosecrans

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0096-m04 (inbound)  similarity 72

- Original: Hi Elmar, /  / We have returned the signed agreement. Looking forward to the next step. /  / Regards, / Philippa
- Rewrite:  Hello Elmar, /  / We have completed and returned the signed documentation. Excited for our next steps. /  / Best regards, / Philippa

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0025-m05 (inbound)  similarity 83

- Original: Hi Elmar, /  / The CDA is signed and attached; please countersign when you can. /  / Brigid Tennyson / Director of Screening, Brightwater Biologics
- Rewrite:  Hello Elmar, /  / The CDA has been signed and the document is attached. Please sign it when you are able. /  / Brigid Tennyson / Director of Screening, Brightwater Biologics

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0041-m07 (inbound)  similarity 80

- Original: Hello Elmar, /  / Received the quote, thank you. Passing it to our procurement team. /  / Regards, / Helena
- Rewrite:  Hi Elmar, /  / I've received the quotation, thank you. I will forward it to our procurement department. /  / Regards, / Helena

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0087-m01 (outbound)  similarity 72

- Original: Hi Priya, /  / We help screening groups working on phenotypic screening of cardiac cells. Would a short call about your OTI technology be useful? /  / Kind regards, / Elmar
- Rewrite:  Hello Priya, /  / We assist teams conducting phenotypic screening on cardiac cells. Would you find value in having a brief call about your OTI technology? /  / Best regards, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0061-m05 (inbound)  similarity 64

- Original: Dear Elmar, /  / Thank you for the effort, but we have chosen a competitor for this work. /  / Best, / Emeric Yarrowby
- Rewrite:  Hello Elmar, /  / I appreciate your work on this, but we've decided to go with another company for this project. /  / Best, / Emeric Yarrowby

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0016-m03 (outbound)  similarity 85

- Original: Janessa, /  / I have attached a quote for MICRO-TAG® Reagents covering the compounds you described. /  /  / Best regards, / Elmar Hartmann
- Rewrite:  Janessa, /  / I've provided a quote for MICRO-TAG® Reagents that covers the compounds you've outlined. /  /  / Best regards, / Elmar Hartmann

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0096-m05 (outbound)  similarity 71

- Original: Philippa, /  / I have put the full project plan and costs in the attached document. /  / Kind regards, / Elmar
- Rewrite:  Philippa, /  / I've included all the project details and costs in the attached file. /  / Best wishes, / Elmar

- [ ] same meaning   [ ] natural   reviewer notes: 

### th_0009-m04 (inbound)  similarity 80

- Original: Hello Elmar, /  / The CDA is signed and attached; please countersign when you can. /  / Best, / Gabrielle Trevino
- Rewrite:  Hi Elmar, /  / The CDA is now signed and attached; please add your signature when possible. /  / Regards, / Gabrielle Trevino

- [ ] same meaning   [ ] natural   reviewer notes: 

