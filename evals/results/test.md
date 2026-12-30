# Results: test questions

10 documents, 406 chunks. Answers and grading: gemini-3.5-flash-lite.

| Retrieval | Evidence in top 6 | MRR |
|---|---|---|
| keyword | 8/28 (29%, 95% CI 15% to 47%) | 0.11 |
| vector | 25/28 (89%, 95% CI 73% to 96%) | 0.66 |
| hybrid | 22/28 (79%, 95% CI 60% to 90%) | 0.56 |
| hybrid_rerank | 25/28 (89%, 95% CI 73% to 96%) | 0.60 |

| Answers | Result |
|---|---|
| Answerable questions answered correctly | 22/28 (79%, 95% CI 60% to 90%) |
| Correct when it chose to answer | 22/26 (85%, 95% CI 66% to 94%) |
| Questions without an answer in the sources, refused | 8/8 (100%, 95% CI 68% to 100%) |

Misses:

- `missing-document` (not_found): I forgot to put a document in the permit kit. What happens to my application?
- `job-search` (answered): The answer misses the key facts about staying to look for a job with a specific permit and registering at the Centro per l'Impiego.
- `mobility-france` (answered): The answer provides contradictory information regarding whether a new permit is needed.
- `tax-code-abroad` (not_found): Can I get a codice fiscale before I move to Italy?
- `disco-isee` (answered): The answer refers to the wrong academic year (2025/2026 instead of 2026/2027).
- `disco-amount` (answered): The answer fails to state the scholarship amount for out-of-town students in the lowest income band.
