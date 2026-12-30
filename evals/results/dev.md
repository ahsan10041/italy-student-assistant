# Results: dev questions

10 documents, 388 chunks. Answers and grading: gemini-3.5-flash-lite.

| Retrieval | Evidence in top 6 | MRR |
|---|---|---|
| keyword | 5/8 (62%, 95% CI 31% to 86%) | 0.36 |
| vector | 8/8 (100%, 95% CI 68% to 100%) | 0.81 |
| hybrid | 8/8 (100%, 95% CI 68% to 100%) | 0.74 |
| hybrid_rerank | 7/8 (88%, 95% CI 53% to 98%) | 0.79 |

| Answers | Result |
|---|---|
| Answerable questions answered correctly | 8/8 (100%, 95% CI 68% to 100%) |
| Correct when it chose to answer | 8/8 (100%, 95% CI 68% to 100%) |
| Questions without an answer in the sources, refused | 2/2 (100%, 95% CI 34% to 100%) |
