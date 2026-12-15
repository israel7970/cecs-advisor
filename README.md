# CSUN CECS Intelligent Academic Advisor

[![CI](https://github.com/israel7970/cecs-advisor/actions/workflows/ci.yml/badge.svg)](https://github.com/israel7970/cecs-advisor/actions/workflows/ci.yml)

An AI advisor and conflict-free schedule builder for CSUN Computer Science and Computer Information Technology majors. It combines neural retrieval and generation (to understand questions and find catalog facts) with symbolic search and rules (to decide and verify), so answers are grounded and schedules are guaranteed to have no time overlap. Everything runs locally and free.

## Screenshots
Elective recommendations by track, from the 2026-2027 catalog with prerequisite checks:

![Electives for the AI track](docs/recs.png)

A conflict-free schedule built from real CSUN class-search sections:

![Schedule builder](docs/schedule.png)

GE requirement tracking, skipping areas the major already covers:

![GE requirements](docs/ge.png)

The demo student shown is synthetic, not a real student.

Full write-up: [Final project report (PDF)](docs/Final_Report.pdf).

## Setup
Requires Python 3.11+ and [Ollama](https://ollama.com).

    git clone https://github.com/israel7970/cecs-advisor.git
    cd cecs-advisor
    ./setup.sh

## Run
    source .venv/bin/activate
    PYTHONPATH=. streamlit run src/app.py

## What it does
- Answers degree, prerequisite and catalog questions with hybrid retrieval (BM25 plus dense embeddings, fused with reciprocal rank fusion), cross-encoder reranking, a self-correcting retrieval loop (CRAG) and deterministic guardrails.
- Builds schedules from real CSUN class-search sections: lecture and lab pairing, prerequisite checks, avoid-day and time limits, a max-unit cap, and an independently verified zero-overlap guarantee.
- Tracks GE areas from a pasted or uploaded transcript (IP grades count as passing, with a note). Courses your major already covers are skipped.
- Recommends electives by track for CS and CIT, helps CIT students choose a Domain Emphasis, and suggests courses that complement a planned schedule.
- Recommends next courses, typical course order, popular courses and scheduling preferences, learned from 500 synthetic student profiles.
- Answers career, trend and research-area questions using free web search (topic only; no student data is sent).
- Looks up what an instructor teaches in a term, and who teaches a course.
- Declines questions unrelated to CSUN academic advising.
- FERPA opt-out: the transcript is ignored and no student data reaches the language model.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how the pieces fit together.

## Evaluation
    python -m pytest -q
    PYTHONPATH=. python -m src.eval_real
    PYTHONPATH=. python -m src.eval_real --with-llm
    PYTHONPATH=. python -m src.recommender --eval

- Unit tests cover the parsers, solver, guardrails, GE logic and recommender.
- The 50-item benchmark (35 standard, 15 adversarial) scores 50/50 in retrieval-only mode and with the local LLM. It measures retrieval and guardrails, not answer wording.
- The recommender is evaluated on held-out synthetic students against random and popularity baselines, with its weights tuned on a separate validation split. It matches the popularity baseline, because the synthetic data contains no patterns beyond course level and prerequisites.
- An ablation study ([docs/ABLATION.md](docs/ABLATION.md)) isolates each component: BM25, dense, hybrid fusion, reranking, exact-match retrieval, CRAG and guardrails. Reproduce it with `PYTHONPATH=. python -m src.ablation --with-llm`.

## Data
- Catalog: CSUN 2026-2027 catalog pages (courses, programs, GE plan), processed into JSON files in data/.
- Class schedule: copied from CSUN class search (Spring 2027 included), parsed and validated per course.
- Students: 500 synthetic profiles generated from the real catalog and its prerequisites, plus aggregate course trends. No real student records are used or stored.

## Import a term's class schedule
1. Open CSUN class search, pick the term and subject (COMP, then CIT) and search.
2. Expand every course's sections, select all text on the page, copy it, and save it in data/raw/schedule_text/.
3. Run:

       python -m src.import_schedule --term "Fall 2027" --file data/raw/schedule_text/comp_fall2027.txt data/raw/schedule_text/cit_fall2027.txt

4. Or paste the text into the Import a term box in the app.

"Staff" means the department has not released the instructor. "ARR" means asynchronous.

## Deviations from the original spec
- Synthetic student profiles and aggregate trends are generated from the real catalog, not real student records. They power the optional "Demo student (synthetic data)" picker and the aggregate bottleneck context.
- Real students supply their own transcript by pasting it, so no real student data is stored.
- The recommender uses statistics learned from the profiles instead of fine-tuning the language model, because synthetic data cannot teach a model anything beyond the generator's own rules.

## Known limitations
- Student profiles are synthetic, generated from the real CSUN catalog. The recommender and its evaluation reflect that synthetic data, not real student behavior.
- The 50-item benchmark was written by the author. It measures retrieval and guardrails, not the wording of the language model's answers.
- The language model runs locally through Ollama, so the app cannot run on free web hosting. A small 3B model can still make mistakes; guardrails reduce but do not remove them.
- Importing a term's class schedule is a manual copy-and-paste step, because CSUN class search has no public API. Term data is a snapshot and changes as CSUN updates sections.
- Raw CSUN catalog HTML pages are not included in this repo; the processed catalog JSON files are. Re-download the pages to rebuild them with src/build_catalog.py.
- Advice is informational. Verify requirements and enrollment details with CSUN.

## Disclaimer
This is an independent student project. It is not affiliated with or endorsed by California State University, Northridge.

## License
MIT. See [LICENSE](LICENSE).
