# Architecture

## Module A: Advisory (RAG)
- Hybrid retrieval: BM25 + dense embeddings in ChromaDB, fused with Reciprocal Rank Fusion.
- Cross-encoder rerank (ms-marco-MiniLM-L-6-v2) over the fused candidates.
- CRAG loop: a relevance check scores retrieved chunks; low scores trigger a query rewrite and a second retrieval.
- Deterministic layers in front of the LLM: exact-match retriever, guardrails (unknown course, false premise, ambiguity, off-topic scope).
- Local generation: Ollama llama3.2:3b.
- Behavioral layer: 500 synthetic student profiles (generated from the real CSUN catalog, prerequisites parsed from catalog text) and aggregate course trends (bottleneck scores from simulated demand vs real Spring 2027 section supply).
- FERPA opt-out: when on (or when a synthetic student has opted out), no personal data reaches the LLM; only public catalog and aggregate trends are used.

## Module B: Schedule optimization
- Importer parses pasted CSUN class-search text into term files (data/real_schedules/term_YYYY_season.json), with per-course section-count validation.
- Solver: backtracking over course bundles (lecture+lab by section number, async ARR sections), hard avoid-day/time limits, max-unit cap, same-term prerequisite chain blocking, transcript-based interlock.
- An independent verifier re-checks every schedule for 0% time overlap.

## Unified router
Chat intent dispatch order: scope guard, professor lookup, domain emphasis, complement courses, web research, GE tracker, elective tracks, schedule, then the RAG router.

## Evaluation
- data/benchmark_real.json: 50 items (35 standard, 15 adversarial). Run: python -m src.eval_real
- Unit tests: python -m pytest -q

## Behavioral recommender (src/recommender.py)
Mined from the 500 synthetic profiles: course popularity by standing, next-term transition probabilities, typical term position per course, and scheduling preferences. Candidates are filtered by catalog prerequisites. Held-out evaluation: python -m src.recommender --eval (hit@3 and recall@5 against popularity baselines). Aggregate data only; nothing is sent to the LLM.
