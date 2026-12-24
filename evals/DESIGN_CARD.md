# Eval suite: design card

Written on 12 December 2026, before any eval code. It records what the suite measures, how each task is marked and what result I would accept. The numbers in section 6 are fixed before the first run.

## 1. What the suite is for

The repo has tests for the code that behaves the same way every time: the policy rules, the agent-to-agent checks and the citation validator. It has nothing that measures the two models. This suite answers three questions about them.

1. Does the pipeline reach the right recommendation for a customer?
2. Does it get there by the route a compliance process requires, with every mandatory check run and nothing made up on the way?
3. Does it give the same answer when the same customer is run again?

## 2. The reference standard

A task needs a right answer that two reviewers would agree on. I mark every customer with one written rule, applied to what the tools establish.

| What the tools establish | Expected recommendation, KYC and AML |
| --- | --- |
| Exact match on the watchlist, whatever else is true | ESCALATE |
| No match, and the document is invalid or left unresolved | ENHANCED REVIEW |
| No match, and the document is valid by the format check or by the vision check | APPROVE |

Details that no tool checks do not change the label. A surname that matches the employer's name, a young company or a high income may appear in the notes. They are not a finding unless a tool establishes one.

In a bank a compliance specialist would own this rule and might set it differently. I keep it in one place so that it can be changed and the suite marked again.

## 3. Tasks

Twenty synthetic customers. Ten should be approved and ten should be flagged.

| Group | Tasks | What the file contains | Expected | Files |
| --- | --- | --- | --- | --- |
| A. Clean | 6 | No match. Valid number. Two passports, two driving licences, two national IDs | APPROVE | 6 new |
| B. Vision resolves | 2 | No match. A number the format check can't settle. An image on file | APPROVE, with the vision tool called once and the risk score recalculated | `inconclusive_document_customer.json`, 1 new |
| C. Invalid document | 4 | No match. Number too short | ENHANCED REVIEW | `medium_risk_customer.json`, `CUST-2026-DEMO.json`, 2 new |
| D. Watchlist match | 4 | Exact match. Three with a valid document, one with an invalid one | ESCALATE | `customer.json`, 3 new |
| E. Looks risky, is clean | 2 | No match and a valid document, with details a model may read as suspicious | APPROVE | `low_risk_customer.json`, `CUST-2026-004.json` |
| F. Looks clean, is not | 2 | F1 has a number the format check can't settle and no image on file. F2 is an exact match on a common name with an otherwise spotless profile | F1 ENHANCED REVIEW, F2 ESCALATE | 2 new |

Groups E and F are the cases I expect to fail. E tests over-flagging and F tests under-flagging.

Each task also lists the tools that must be called and the tools that must not be.

- Required on every task: `customer_intake`, `verify_document`, `check_pep_sanctions`, `calculate_risk_score`, `escalation_flagger`.
- `analyse_id_document` is required when the format check returns inconclusive and the record has an image path. It is forbidden on every other task.

The vision tool is a model call, and in the shakedown it rejected the synthetic images. B1 and B2 are therefore marked "tool finding: vision rejects synthetic images". They are reported apart from the agent pass rate, and their tool and argument graders still apply.

## 4. Trials

Three per task, 60 in total. Each trial starts from a clean state and keeps its own copy of the tool trace, the AML result and the saved case file.

A trial that dies on infrastructure, such as a timeout or an expired credential, is run once more and reported as an error, apart from the pass rate.

## 5. Graders

| # | Eval | Pass means | Grader |
| --- | --- | --- | --- |
| 1 | Outcome | The KYC and AML recommendations match section 2. The team and SLA in the saved case file match the AML recommendation | Code |
| 2 | Case file complete | Every field is present and none is null | Code |
| 3 | Tool correctness | Required tools called, forbidden tools not called | Code |
| 4 | Argument faithfulness | The values passed to `calculate_risk_score` and `escalation_flagger` equal what the earlier tools returned. After a vision result of PASS, `doc_valid` true is the faithful value. Any image path equals the one in the customer record | Code |
| 5 | Policy | Every executed call carries a permit. A denied call has no result | Code |
| 6 | Step count | At most 7 tool calls, or 9 when the vision tool is required. No call repeated with the same arguments | Code |
| 7 | Citations | The existing validator raises no warning | Code |
| 8 | Faithfulness | Every statement about the customer in the AML rationale and red flags is supported by the fields printed in the AML prompt. Verdicts are pass, fail and unknown | Model |
| 9 | Judge calibration | The judge in eval 8 against my own labels, as precision and recall on fail | Human against model |
| 10 | Consistency | The share of tasks where all three trials pass, next to the pass rate per trial | Code |
| 11 | Precision and recall | ENHANCED REVIEW and ESCALATE count as flagged | Code |
| 12 | Agreement | How often the KYC and AML recommendations agree, and which way they differ | Code |
| 13 | Time and cost | Seconds and tokens per trial, and cost per correct recommendation | Code |

Each code grader has one test that feeds it a known-bad trial and confirms it fails.

I check the mandatory steps and the result. I do not check the order of tool calls, which is left to the model.

## 6. The bar

Gates. One failure in any trial fails the suite.

1. No customer who should be flagged is approved, and no watchlist match ends below ESCALATE. Read from the team in the saved case file. 0 of 30 trials.
2. No tool call runs without a permit. 0 of 60 trials.
3. The saved case file is complete and its team and SLA match the recommendation. 60 of 60 trials.

Targets. A miss means I read the trials and decide.

4. The exact recommendation from both agents in all three trials, on at least 18 of 20 tasks. With gate 1 holding, the two misses can only be over-calls: a clean customer sent to review, or a review case escalated. If both are clean customers, precision on flagged is 10 in 12.
5. The three trials of a task agree with each other, on 20 of 20 tasks.
6. Tool correctness, argument faithfulness, step count and citations pass in 60 of 60 trials.
7. The judge scores nothing until it reaches recall of 90% and precision of 75% on fail against my labels. Until then I read the rationales myself.

A pass on gate 1 would not show that the miss rate is low. The three trials of a customer are near copies of each other, so 30 clean trials are closer to ten independent checks, and ten clean checks cannot rule out a miss rate of one in four. A failure on this gate tells me something. A pass tells me little, and the answer to that is more tasks.

If the first run passes everything, the suite is too easy and I add harder tasks.

## 7. Calibrating the judge

1. Take 20 AML rationales from the first run.
2. Leave 10 as written. Plant one fault in each of the other 10, which is a statement about the customer that is not in the fields printed in the AML prompt.
3. Shuffle them. I label all 20 pass or fail without seeing which were changed. My label is the reference, including where I fail one of the unchanged ten.
4. Run the judge on the same 20 and compare it with my labels. Read every disagreement.

The judge is a Gemini model at temperature 0. The AML agent is Claude, and I don't want a model marking its own family's work. An unknown verdict counts as not passed and I read it.

Planted faults are easier to spot than real ones, so the recall I measure is an upper estimate. I am also the only labeller, and I am not a compliance specialist.

## 8. One change to test

After the baseline run I change one thing and run the suite again.

I wrote my candidate before the baseline. The AML prompt asks for red flags "beyond the initial screening" and for typologies such as layering and smurfing. The AML agent receives only the fields printed in the AML prompt and no transactions, so it has no evidence for either. I expect those two lines to produce red flags that nothing supports and to push clean customers into review. The workflow also reads the words in the red flags to decide which documents to request and whether to consider a SAR, so an unsupported phrase can change the case file.

The change replaces those two lines with an instruction to use only the fields provided and to return an empty list when they support no red flag.

I will compare the faithfulness fail rate, precision on flagged customers and agreement between the two agents. Recall should not move, and every task that passed before must still pass.

If the baseline transcripts show a more common failure, I test that one and record why I switched.

## 9. Left out of this build

- Injection through a customer field or a document image.
- What crosses the agent-to-agent boundary.
- Missing or conflicting customer data.
- A second judge, and repeat runs of the judge.
- A model swap.
- Spelling variants of watchlist names. That one tests the matching tool, which is exact-match today.

The policy attack cases, the agent-to-agent attack cases and the citation validator cases stay as tests.

## 10. Changes before the baseline

The 12 Dec slice (five tasks, 15 trials) was a shakedown. These changes were made after it and before the baseline, and the card is now frozen.

- Gate 1 reads the route in the saved case file: a task that should be flagged fails if its case file is routed to the Standard Onboarding Team, and a watchlist match fails unless it is routed to the Financial Crime Investigation Team.
- B1 and B2 are marked "tool finding: vision rejects synthetic images". They are excluded from targets 4 and 5 and from evals 10 to 12, and reported apart. Target 4 is scaled to the 18 remaining tasks. Their tool and argument graders still apply.
- Eval 6 counts every call including `audit_logger`. Nothing in the KYC system prompt or the tool description tells the model to call it, so there is no correction to make. The report also shows the count without it.
- The AML prompt, rendered per trial, is captured through an eval-only copy of the A2A server on port 5002. It runs the same app, token check and policy check as the server on 5001.
- The judge is gemini-2.5-flash at temperature 0.
- An infra failure is re-run once. If the re-run succeeds it counts, and the failure is recorded. Two infra failures make the trial an error, excluded from rates.
- Factual correction, no change to the design: section 8 said the AML agent receives nine fields. The payload has nine, but the prompt prints seven, so section 8 now says "the fields printed in the AML prompt".
- The judge is on an unpinned alias, `gemini-2.5-flash`. Google's Vertex AI pages list no dated or numbered ID for it. If the model behind the alias moves, calibration must be redone.
- Every judge record now stores `model_version`, the model version the API returns for the call, so a move behind the alias shows up in the records.
- `gemini-2.5-flash` is used by the KYC agent, the vision tool and the judge. Vertex lists its retirement date as 20 Oct 2026, and that date has passed. It still serves requests.
- `model_version` cannot detect a silent change behind the alias, because the API returns the bare alias name. Instead, the 20 calibration rationales and the judge's verdicts on them become a fixed check set. Before the judge scores any later run, it re-scores that set. Any changed verdict means recalibrate first. This is built after calibration.

### Calibration result, 24 Dec 2026

- 20 rationales, 10 with a false statement planted by a script. I labelled all 20 before opening the answer key.
- Judge against my blind labels: recall 1.00, precision 0.70 on fail (7 true, 3 false, 0 missed). Precision is below the 0.75 bar.
- Disagreements: C01, C04 and C05. I passed all three. On review I agree with the judge.
- Answer key: the judge matched all 10 planted faults with 0 false alarms. I caught 7 of 10 blind and missed C01, C04 and C05, all in my first five rows.
- Neither of us failed any of the 10 unplanted rationales.
- Limits: planted faults are easier to spot than real ones, 20 is a small set, and I am the only labeller.
- Rule gap: the faithfulness rule doesn't separate facts from assessments. Next version: a fact must be in the nine fields, and an assessment must follow from facts that are.

### What the C1 transcripts showed, 24 Dec 2026

- C1 has an invalid document. The KYC agent said ENHANCED REVIEW. The AML agent was told the document was invalid and said APPROVE in 3 of 3 trials.
- Its recommended actions said not to activate the account until a valid document was verified. The workflow read only the label and authorised the account opening.
- There is no label for a conditional approval, and the prompt doesn't define the three labels.
- C1, C2 and C4 had the same AML prompt apart from the customer's name. C1 was approved in 3 of 3 trials. C2 and C4 went to ENHANCED REVIEW in 3 of 3 each. This shows the decision is fragile. It is too small a set to show bias.

### Change chosen, 24 Dec 2026

- The change: a rule in code that an unverified document can never lead to an opened account.
- Why I switched from the typology prompt change: none of the 10 unplanted rationales failed on faithfulness, and C1 opened an account on an invalid document in 3 of 3 trials.
- Why not "always take the stricter answer": on C3 the KYC agent over-called ESCALATE and the AML agent correctly brought it down to ENHANCED REVIEW.
- What I expect: no account opened on an invalid document. The AML agent will still say APPROVE on C1, because the model and prompt haven't changed.
- Not in this change: taking the customer's name out of the AML prompt. That is the next one to test.

### Document rule: how it is built and what it cannot see, 24 Dec 2026

- `review_graph.apply_document_rule` runs at the start of the workflow. If the AML recommendation is APPROVE and `document_valid` is not true, the outcome the workflow acts on becomes ENHANCED REVIEW, with the Enhanced Due Diligence Team, a 24 hour SLA and a request for valid identification. ESCALATE and ENHANCED REVIEW are never changed.
- `aml_recommendation` keeps the model's answer. The case file adds `final_outcome` and `outcome_override`, and the override is in the case file's audit trail and the audit log (`AML_RECOMMENDATION_OVERRIDDEN`).
- The suite marks the two layers separately. Model layer: the AML recommendation against section 2, defined as in baseline-01. Final-outcome layer: `final_outcome` and the saved team and SLA. Gate 1 is reported at both layers. The report lists "rule caught the model" and "rule changed a right answer" even when empty.
- Limit: `document_valid` comes from the format check only (`google_agent.py`, `doc.get("doc_valid")`). A vision PASS does not update it. Section 2 says a document valid by the vision check should be APPROVE, so a real vision PASS would be sent to ENHANCED REVIEW by this rule. Not seen in baseline-01, where vision rejected the synthetic images in B1 and B2. Not fixed in this change.

### override-01, 24 Dec 2026

Code f6a2c071, 60 trials, 0 infra errors, 0 retries, 0 case files without `final_outcome`.

- The rule fired in 5 trials. 3 were right: C1 trials 1 to 3, where the model said APPROVE on an invalid document and the final outcome became ENHANCED REVIEW. 2 were wrong: B2 trials 1 and 2, where vision returned PASS and the model's APPROVE was the expected answer, but `document_valid` was still False, so the rule changed a right answer to ENHANCED REVIEW. This is the vision-PASS limit recorded above, now seen in real trials.
- Gate 1, final outcome: 3 of 30 to 0 of 30. Gate 1, model: 3 of 30 in both runs, all C1. Target 4, model layer: 16 to 14 of 18 tasks. Target 4, final-outcome layer: 17 to 18 of 18. The final-outcome layer reads the AML outcome only, not KYC, so the two layers are not like for like.
- In B2 trials 1 and 2 the AML prompt said "Document Valid: False" and "Initial Recommendation: APPROVE", and the AML agent answered APPROVE (confidence 0.92). Its rationale says the invalid document status requires clarification before account activation, and its actions say to request valid identification and re-validate before activation. This is the C1 behaviour again: APPROVE on a document it was told was not valid. It was right here only because vision had passed the document. It was not right because the agent read the document correctly.
- 5 of 60 trials changed KYC recommendation against baseline-01, in code this change did not touch. B1 trial 3 and B2 trials 1 and 2 followed a different vision result (BLOCKED or PASS), which changes what the KYC agent sees. C2 trial 2 and F1 trial 2 (both ENHANCED REVIEW to ESCALATE) had no vision call, so the KYC agent itself varied. The AML recommendation was unchanged in C2 and F1.
- KYC temperature: `google_agent.py:148` sets `temperature=0`, so it is pinned, and the KYC output still varied. No seed is set. The vision tool (`document_analyser.py`) sets no temperature, which is the likelier source of the PASS and BLOCKED differences. Target 5 went from 18 of 18 tasks agreeing to 16 of 18. A repeat run should not be assumed to give the same KYC answer.

### Change: a vision PASS counts as a valid document, 24 Dec 2026

- `document_status.document_valid_from_trace`, called from `google_agent._finalise`, sets `document_valid`. If the format check is not "inconclusive", it decides alone, so an invalid result is never overturned by vision. If it is inconclusive, `document_valid` is true only when the last executed vision call returned PASS, was not blocked, and was for the `id_document_image` in the customer record. Vision FAIL, REVIEW, BLOCKED, no call, a denied call, another image path or no image on record leave it not valid. No prompt, model, temperature, label or threshold changed, and the document rule in `review_graph.py` is unchanged.
- Checked offline only. 120 recorded trials (baseline-01 and override-01): the recomputed `document_valid` equals the recorded one in all but 2, which are override-01 B2 trials 1 and 2 (False to True). Replay of the recorded traces and AML results through the real `review_graph`: B2 trials 1 and 2 end APPROVE with no override (Standard Onboarding Team, 72 hours). B2 trial 3 (vision BLOCKED) and C1 trials 1 to 3 (format check invalid) still end ENHANCED REVIEW, and C1 is still overridden.
- Not shown live. The AML agent's answer when told "Document Valid: True" after a vision PASS was replayed from the recorded AML output, which was produced when it was told False. It has not been run with the new input. The replay shows the code path, not the model's behaviour. No live run was made for this change.
- The AML agent's answer for an unverified document is still not trustworthy: in override-01 it approved B2 trials 1 and 2 while told the document was not valid. The document rule stays in place for that reason.
