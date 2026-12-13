

[![CI](https://github.com/israel7970/cecs-advisor/actions/workflows/ci.yml/badge.svg)](https://github.com/israel7970/cecs-advisor/actions/workflows/ci.yml)

## Known limitations
- Student profiles are synthetic, generated from the real CSUN catalog. The recommender and its evaluation reflect that synthetic data, not real student behavior.
- The 50-item benchmark was written by the author. It measures retrieval and guardrails, not the wording of the language model's answers.
- The language model runs locally through Ollama, so the app cannot run on free web hosting. A small 3B model can still make mistakes; guardrails reduce but do not remove them.
- Importing a term's class schedule is a manual copy-and-paste step, because CSUN class search has no public API. Term data is a snapshot and changes as CSUN updates sections.
- Raw CSUN catalog HTML pages are not included in this repo; the processed catalog JSON files are. Re-download the pages to rebuild them with src/build_catalog.py.
- Advice is informational. Verify requirements and enrollment details with CSUN.

## Disclaimer
This is an independent student project. It is not affiliated with or endorsed by California State University, Northridge.
