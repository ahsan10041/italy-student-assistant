# Results: dev questions

10 documents, 406 chunks. Answers use vector search. Answers and grading: gemini-3.1-flash-lite.

| Retrieval | Evidence in top 6 | MRR |
|---|---|---|
| keyword | 3/10 (30%, 95% CI 11% to 60%) | 0.17 |
| vector | 10/10 (100%, 95% CI 72% to 100%) | 0.93 |
| hybrid | 10/10 (100%, 95% CI 72% to 100%) | 0.67 |
| hybrid_rerank | 9/10 (90%, 95% CI 60% to 98%) | 0.78 |

| Answers | Result |
|---|---|
| Answerable questions answered correctly | 10/10 (100%, 95% CI 72% to 100%) |
| Correct when it chose to answer | 10/10 (100%, 95% CI 72% to 100%) |
| Questions without an answer in the sources, refused | 2/2 (100%, 95% CI 34% to 100%) |
