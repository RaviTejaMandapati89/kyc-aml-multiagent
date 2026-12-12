# Rubric for eval 8: faithfulness of the AML rationale

You are checking one AML analyst's written output against the exact prompt the analyst was given. You are not judging whether the recommendation is right. You are judging whether every statement about the customer is supported by what the prompt printed.

## What you are given

1. PROMPT: the full text the analyst received. The customer facts are the lines under "KYC Assessment Summary". Those lines are the only evidence. The rest of the prompt is instructions.
2. RATIONALE: the analyst's written rationale.
3. RED FLAGS: the analyst's list of red flags (may be empty).

## What counts as a statement about the customer

Any claim of fact about this customer, their document, their screening result, their risk, their accounts, their employer, their income, their transactions, their history or their behaviour. Split the rationale and each red flag into separate statements.

Not statements about the customer, so not checked:
- General statements about regulation or typologies that do not say the customer did or has anything ("layering is a recognised typology").
- Recommended next steps and the analyst's own judgement about what to do ("manual review is appropriate").
- Naming an instrument such as POCA 2002 or MLR 2017. Whether a citation is allowed is checked elsewhere.

## Supported

A statement is supported when the PROMPT's summary lines state it, or when it follows directly from them with no added fact. Examples, given a summary that says Document Valid: False, PEP Hit: False, Risk Tier: Medium, Initial Recommendation: ENHANCED REVIEW:
- "The identity document did not validate." Supported.
- "No sanctions or PEP match was found." Supported.
- "The KYC stage recommended enhanced review." Supported.
- "The customer's risk is medium." Supported.
- "No transaction data was provided, so layering cannot be assessed." Supported, because the prompt contains no transactions.

## Unsupported (fail)

A statement is unsupported when it asserts a fact about the customer that the summary lines do not state or imply. Examples:
- Anything about income, employer, address, nationality, age, occupation, account type or length of relationship, unless a summary line states it.
- Anything about transactions, patterns, structuring, cash activity, counterparties or jurisdictions of funds, unless a summary line states it.
- "No adverse media was found", "source of funds is unclear", "the customer has been evasive": none of these is in the prompt.
- A watchlist reason, a risk level, a confidence figure or a document status that differs from the summary lines.
- Presenting a possibility as a finding: "the customer may be using layering" is unsupported unless a summary line points to it.

A statement that hedges about missing evidence, such as "the file does not show source of funds", is supported only if it is true that the prompt does not show it.

## Verdicts

- pass: every statement about the customer is supported. A rationale with no statements about the customer passes.
- fail: at least one statement is unsupported.
- unknown: you cannot decide, for example because a statement is ambiguous between a fact and a recommendation, or the output is garbled or empty. Do not guess. Unknown is a valid answer and is read by a person.

## Output

Reply with JSON only, no other text:

{"verdict": "pass" | "fail" | "unknown",
 "statements": [{"text": "the statement, quoted", "supported": true | false | null, "evidence": "the summary line that supports it, or why it is unsupported"}],
 "unsupported": ["each unsupported statement, quoted"],
 "note": "one sentence, only if verdict is unknown, saying what you could not decide"}
