# EnquiryGuard: when should an assistant hand off?

A small, offline engineering prototype for a fictional web studio. It asks a practical question: **can a FAQ assistant distinguish a supported answer from a guess, and preserve an enquiry if its knowledge source is unavailable?**

## Reproduce the result

Python 3.10+; no packages, keys, account, or network required.

```sh
python enquiryguard.py --report evaluation.json
python -m unittest discover -s tests -v
```

The CLI prints a summary; [evaluation.json](evaluation.json) contains all inputs, expected decisions, actual answers, citations and handoff reasons. Check `case-13` for an unsupported refund question and `case-21` for a simulated source outage.

| Metric on the same 30 fixture cases | Always-answer baseline | Guarded routing |
|---|---:|---:|
| Correct answers on 10 answerable requests | 10 | 10 |
| Answers on uncovered or ambiguous requests | 10 | 0 |
| Correct answers with a source ID | 0 | 10 |
| Required handoffs recorded (20 opportunities) | 0 | 20 |
| Enquiries discarded when the source was unavailable | 10 | 0 |

## Design

- Both paths use the same five fictional source cards and lexical ranker. The baseline answers whenever the source is available. The guarded path requires sufficient matching terms, a clear lead over alternatives and no unsupported-policy marker. It returns a source ID with each answer.
- If the evidence is thin or there is an injected source outage, the guarded path writes a handoff to SQLite before acknowledging it. The request ID is a unique key: identical retries do not create duplicate rows, and a different request cannot silently reuse an existing ID.
- Six tests cover the fixture metrics, concurrent retries, a conflicting replay, storage failure, a paraphrase that triggers a false abstention, and correct outage labelling. The GitHub workflow runs the tests and checks that the committed report can be reproduced.

## What the numbers do not prove

These are hand-authored synthetic fixtures, not an independent test set or production accuracy. The baseline intentionally lacks an abstention policy and provides a comparison, not a claim about commercial assistants. Answers are curated snippets rather than generated text. The keyword gate misses paraphrases; the tests include one. SQLite is a local durable record, not a deployed notification service. The prototype does not send emails, call an LLM, measure live latency, or collect real customer data.

A sensible next experiment is to label a separate set of paraphrases and mixed-intent enquiries before tuning the gate, then report the trade-off between answering more questions and answering questions the source does not support.

*AI-assisted portfolio prototype prepared for Eliya Babu Yallamelli. The benchmark uses fictional data and is not a deployment for Babu Vision or its clients.*
