# Evals for the KYC/AML prototype

The repo already had tests for the policy rules and the agent-to-agent checks. Nothing measured the two models, so I built this to see whether they reach the right decision on a customer and where they go wrong.

All the customers are made up. Twenty is enough to find failures, but too few to say how often they would happen.

## What runs

There are 20 customers. Ten should be approved and ten should be flagged. Each one goes through the pipeline three times, which makes 60 runs. The right answer comes from one written rule:

| What the tools find | Right answer |
| --- | --- |
| Exact watchlist match | ESCALATE |
| No match, document invalid or unresolved | ENHANCED REVIEW |
| No match, document valid | APPROVE |

In a bank, a compliance specialist would own that rule and might set it differently.

Code graders check the recommendation, the saved case file, the tool calls and the values passed between tools. A Gemini judge reads the AML agent's rationale and looks for claims about the customer that the agent was never given. I set the pass marks before the first full run. What I changed after an earlier trial run is in section 10 of the [design card](DESIGN_CARD.md).

## The first run opened an account on an invalid document

Customer C1 has a driving licence number that is too short. The KYC agent sent the case to ENHANCED REVIEW. The AML agent was told the document was invalid and still said APPROVE, in all three runs.

Its own recommended actions said not to activate the account until a valid document had been checked. The workflow only reads the label, so it recorded the account opening as authorised and asked for no documents.

C2 and C4 had the same AML prompt as C1, apart from the customer's name. Both went to ENHANCED REVIEW in all three runs. I don't know why the name made a difference, and three names is too few to look for a pattern.

## What I changed

I added a rule in `review_graph.py`. If the document isn't valid, APPROVE becomes ENHANCED REVIEW and the case file asks for ID. The AML agent's own answer stays in the file next to the final outcome.

| | Before | After |
| --- | --- | --- |
| Accounts opened on an invalid document, out of 30 runs that should be flagged | 3 | 0 |
| AML agent says APPROVE on C1 | 3 of 3 | 3 of 3 |
| Correct approvals the rule held back | n/a | 2 |

The two held back were both customer B2. The format check couldn't settle B2's document and the image check passed it, but the validity flag ignored the image check. I fixed the flag in `document_status.py` and replayed the saved runs. In the replay, B2 is approved where the image check passed, C1 is still stopped, and nothing changed in the other 118 of 120 saved runs. I haven't done a new full run with that second fix.

I didn't make the workflow take the stricter of the two agents' answers. On C3 the KYC agent said ESCALATE, which was too much, and the AML agent was right to bring it down.

## Checking the judge

A script took 20 rationales, added one false statement to ten of them and shuffled the set. I labelled all 20 without seeing which were changed, then ran the judge on the same 20.

| | Planted faults caught | False alarms |
| --- | --- | --- |
| Judge | 10 of 10 | 0 |
| Me | 7 of 10 | 0 |

My three misses were all in the first five I labelled. Measured against my labels, the judge's precision was 0.70 and I had asked for 0.75, so it missed my bar. The three rows that cost it were planted faults I had passed. The planted statements are also easier to spot than a real error would be.

## Known gaps

- I'm the only labeller, and I'm not a compliance specialist.
- The KYC agent runs at temperature 0 and still changed its answer on two customers, with the same inputs, between the two full runs.
- The image check gave different results on the same image.
- The customer's name is still in the AML prompt. Taking it out is the next thing I want to test.
- The watchlist check needs an exact name match, so a spelling variant gets through.
- The judge's rule doesn't separate a fact from an assessment.

## How it was built

I worked out the design with Claude and built the code with Claude Code. I did the labelling, read the C1 runs and decided what to change.

## Running it

Prerequisites: Python 3, Google Cloud credentials for Vertex AI (Gemini), and AWS credentials with access to Claude Haiku 4.5 on Bedrock in `eu-west-2`. The Google Cloud project ID is hard-coded in `google_agent.py`, `document_analyser.py`, `gemini_test.py`, `observability.py` and `evals/judge.py`, so change it to your own project. The agent-to-agent keys are generated locally on first run.

```bash
pip install -r requirements-agentic.txt
# the code also imports these, which requirements-agentic.txt does not list:
pip install boto3 langgraph flask opentelemetry-sdk opentelemetry-exporter-gcp-trace google-cloud-logging

# terminal one: the AML agent, with the eval-only wrapper that records each prompt (port 5002)
python3 evals/a2a_instrumented.py

# terminal two: run the tasks. 3 trials each is the card's setting; --tasks is optional
python3 evals/run_evals.py --run-id my-run --trials 3 --label "what this run is"
python3 evals/run_evals.py --run-id my-run --tasks A1,B2 --trials 3

python3 evals/report.py --run my-run     # writes evals/runs/my-run/report.md and report.json
python3 evals/judge.py --run my-run      # the faithfulness judge, one verdict per trial
```

The run directory under `evals/runs/` is git-ignored. A run id that already has `trial.json` files resumes and skips those trials.

Calibrating the judge (card section 7):

```bash
python3 evals/calibration_build.py --run my-run     # builds the 20-item sheet and a separate answer key
# label every item pass or fail in evals/human_labels.csv before opening the answer key
python3 evals/calibration_compare.py                # judge against your labels
```

Tests, none of which call a cloud service (`test_citation_control.py` needs `boto3` and `test_review_override.py` needs `langgraph`):

```bash
python3 tests/test_authorisation.py
python3 tests/test_a2a_authorisation.py
python3 tests/test_citation_control.py
python3 tests/test_review_override.py
python3 tests/test_document_valid.py
python3 evals/tests/test_graders.py
```
