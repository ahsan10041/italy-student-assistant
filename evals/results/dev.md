# Results: dev questions

10 documents, 393 chunks. Answers and grading: gemini-3.5-flash-lite.

| Retrieval | Evidence in top 6 | MRR |
|---|---|---|
| keyword | 4/8 (50%, 95% CI 22% to 78%) | 0.25 |
| vector | 8/8 (100%, 95% CI 68% to 100%) | 0.66 |
| hybrid | 7/8 (88%, 95% CI 53% to 98%) | 0.60 |
| hybrid_rerank | 8/8 (100%, 95% CI 68% to 100%) | 0.85 |

| Answers | Result |
|---|---|
| Answerable questions answered correctly | 8/8 (100%, 95% CI 68% to 100%) |
| Correct when it chose to answer | 8/8 (100%, 95% CI 68% to 100%) |
| Questions without an answer in the sources, refused | 2/2 (100%, 95% CI 34% to 100%) |
