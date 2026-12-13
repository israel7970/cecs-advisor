# Ablation study

Benchmark: 35 standard and 15 adversarial items (data/benchmark_real.json). Top-4 chunks per query. Reproduce with `PYTHONPATH=. python -m src.ablation --with-llm`.

## Retrieval components (standard items)

An item passes only if every expected fact appears in the retrieved text. Recall is the average share of expected facts found.

| Configuration | Items passed | Mean recall |
|---|---|---|
| 1. BM25 only | 25/35 | 77.1% |
| 2. Dense only | 15/35 | 56.2% |
| 3. Hybrid (BM25 + dense, RRF) | 23/35 | 75.2% |
| 4. Hybrid + cross-encoder rerank | 31/35 | 90.0% |
| 5. + exact course-code match | 35/35 | 100.0% |
| 6. Full engine with CRAG rewrite | 35/35 | 100.0% |
| 7. Full engine, CRAG rewrite disabled | 35/35 | 100.0% |

CRAG triggered on 3 of 35 standard questions.

## By question type (items passed)

| Configuration | min_grade | prerequisites | program | title | units |
|---|---|---|---|---|---|
| 1. BM25 only | 4/5 | 7/10 | 4/5 | 5/10 | 5/5 |
| 2. Dense only | 1/5 | 5/10 | 5/5 | 3/10 | 1/5 |
| 3. Hybrid (BM25 + dense, RRF) | 1/5 | 7/10 | 4/5 | 6/10 | 5/5 |
| 4. Hybrid + cross-encoder rerank | 5/5 | 10/10 | 4/5 | 7/10 | 5/5 |
| 5. + exact course-code match | 5/5 | 10/10 | 5/5 | 10/10 | 5/5 |
| 6. Full engine with CRAG rewrite | 5/5 | 10/10 | 5/5 | 10/10 | 5/5 |
| 7. Full engine, CRAG rewrite disabled | 5/5 | 10/10 | 5/5 | 10/10 | 5/5 |

## Guardrails (adversarial items)

| Configuration | Items passed |
|---|---|
| Engine without guardrails, retrieval only | 0/15 |
| Engine without guardrails, with local LLM | 0/15 |
| Full system (guardrails + engine) | 15/15 |

Full system on all 50 items: 50/50.
## Findings
- The cross-encoder reranker is the largest general gain: it lifts hybrid retrieval from 23 to 31 of 35 items and recall from 75% to 90%.
- Exact course-code matching closes the remaining gap (31 to 35 of 35). Questions that name a course need that course's own chunk, which semantic ranking alone does not guarantee.
- Dense retrieval alone is weakest (15 of 35). Benchmark questions are keyword-heavy (course codes, program names), which favors BM25.
- Hybrid fusion did not beat BM25 alone on this benchmark (23 vs 25 items). Its value appears once the reranker reorders the fused candidates.
- CRAG had no measurable effect here. It triggered on 3 of 35 questions, and results were identical with the rewrite disabled, because exact matching already retrieves the right chunks for those questions.
- Guardrails are what make the adversarial items pass: 0 of 15 without them, including with the local LLM, versus 15 of 15 with them.

## Caveats
- The benchmark is small (50 items) and was written by the author. The retrieval stack was developed against it, so the 100% results show the components work together on these questions, not how they generalize.
- Adversarial items pass only if the answer contains a marker phrase for the expected behavior. A model could refuse or correct in other words and be scored as failing.
