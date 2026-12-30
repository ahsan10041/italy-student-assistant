# Results: test questions

10 documents, 406 chunks. Answers use vector search. Answers and grading: gemini-3.1-flash-lite.

| Retrieval | Evidence in top 6 | MRR |
|---|---|---|
| keyword | 7/28 (25%, 95% CI 13% to 43%) | 0.10 |
| vector | 21/28 (75%, 95% CI 57% to 87%) | 0.60 |
| hybrid | 18/28 (64%, 95% CI 46% to 79%) | 0.54 |
| hybrid_rerank | 22/28 (79%, 95% CI 60% to 90%) | 0.66 |

| Answers | Result |
|---|---|
| Answerable questions answered correctly | 18/28 (64%, 95% CI 46% to 79%) |
| Correct when it chose to answer | 18/26 (69%, 95% CI 50% to 83%) |
| Questions without an answer in the sources, refused | 8/8 (100%, 95% CI 68% to 100%) |

Misses:

- `work-summer` (answered): The answer fails to explicitly state that working full-time in August is prohibited despite the yearly hour limit.
- `missing-document` (not_found): I forgot to put a document in the permit kit. What happens to my application?
- `job-search` (answered): The answer fails to mention that you must register with the Centro per l'Impiego.
- `no-permit-care` (answered): The answer fails to name the specific card (STP) and does not state the six-month duration.
- `tax-code-office` (answered): The reference states that the Questura issues the codice fiscale for non-EU students, not the Revenue Agency.
- `tax-code-abroad` (not_found): Can I get a codice fiscale before I move to Italy?
- `disco-isee` (answered): The answer provides an incorrect threshold of 40,000 euros instead of the correct 28,339.88 euros.
- `disco-amount` (answered): The scholarship amount provided in the answer is incorrect compared to the reference value.
- `disco-permit-proof` (answered): The answer provides an incorrect deadline of 11 August 2026 instead of the 10 February 2027 deadline specified in the reference.
- `isee-independent` (answered): The answer fails to mention the mandatory requirement of having a minimum annual work income of 9,000 euros.
