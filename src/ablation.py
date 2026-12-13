"""Ablation study over data/benchmark_real.json.

Standard items: which retrieval components find all expected facts.
Adversarial items: what the guardrails add over the bare engine.

Run: PYTHONPATH=. python -m src.ablation [--with-llm]
"""

import argparse
import json
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

import src.advisory_engine as AE
import src.retriever as R
from src.eval_real import BEHAVIOR_MARKERS, evaluate
from src.router import UnifiedAdvisorRouter

ROOT = Path(__file__).resolve().parent.parent
TOP_K = 4


@contextmanager
def fusion_only(idx):
    orig = R.reciprocal_rank_fusion
    if idx is not None:
        R.reciprocal_rank_fusion = lambda lists, k=60, **kw: orig([lists[idx]], k=k)
    try:
        yield
    finally:
        R.reciprocal_rank_fusion = orig


@contextmanager
def no_rewrite():
    orig = AE.rewrite_query_for_catalog
    AE.rewrite_query_for_catalog = lambda q: q
    try:
        yield
    finally:
        AE.rewrite_query_for_catalog = orig


def text_of(chunks) -> str:
    return " ".join(c.text for c in chunks).lower()


def run(name, fn, std):
    ok, rec = 0, 0.0
    kinds = defaultdict(lambda: [0, 0])
    for it in std:
        try:
            text = fn(it["question"])
        except Exception:
            text = ""
        kws = it.get("expected_keywords") or []
        hits = [k for k in kws if k.lower() in text]
        passed = bool(kws) and len(hits) == len(kws)
        ok += passed
        rec += len(hits) / len(kws) if kws else 0.0
        kinds[it["kind"]][1] += 1
        kinds[it["kind"]][0] += passed
    return {"name": name, "passed": ok, "n": len(std), "recall": rec / len(std), "kinds": {k: tuple(v) for k, v in kinds.items()}}


def adversarial(items, answer_fn):
    ok = 0
    for it in items:
        markers = BEHAVIOR_MARKERS.get(it.get("expected_behavior") or "", [])
        try:
            ans = answer_fn(it["question"]).lower()
        except Exception:
            ans = ""
        ok += any(m in ans for m in markers)
    return ok


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-llm", action="store_true")
    args = parser.parse_args()

    items = json.loads((ROOT / "data" / "benchmark_real.json").read_text(encoding="utf-8"))["items"]
    std = [i for i in items if i["category"] == "standard"]
    adv = [i for i in items if i["category"] == "adversarial"]

    router = UnifiedAdvisorRouter()
    engine = router.advisory_engine
    retr = engine.retriever
    exact = type(retr) is not R.HybridCatalogRetriever
    base = R.HybridCatalogRetriever.retrieve

    def base_fn(idx, rerank):
        def fn(q):
            with fusion_only(idx):
                return text_of(base(retr, query=q, top_k=TOP_K, use_reranker=rerank))
        return fn

    crag_hits = []

    def engine_fn(q):
        res = engine.advise(q, use_llm=False)
        crag_hits.append(res.crag_triggered)
        return text_of(res.retrieved_chunks)

    def engine_norewrite_fn(q):
        with no_rewrite():
            return text_of(engine.advise(q, use_llm=False).retrieved_chunks)

    configs = [
        ("1. BM25 only", base_fn(0, False)),
        ("2. Dense only", base_fn(1, False)),
        ("3. Hybrid (BM25 + dense, RRF)", base_fn(None, False)),
        ("4. Hybrid + cross-encoder rerank", base_fn(None, True)),
    ]
    if exact:
        configs.append(("5. + exact course-code match", lambda q: text_of(retr.retrieve(query=q, top_k=TOP_K, use_reranker=True))))
    configs.append(("6. Full engine with CRAG rewrite", engine_fn))
    configs.append(("7. Full engine, CRAG rewrite disabled", engine_norewrite_fn))

    results = []
    for name, fn in configs:
        r = run(name, fn, std)
        results.append(r)
        print(f"{name:42s} {r['passed']:>2}/{r['n']}  recall {r['recall']:.1%}")

    n_crag = sum(crag_hits)
    no_guard = adversarial(adv, lambda q: engine.advise(q, use_llm=False).answer)
    no_guard_llm = adversarial(adv, lambda q: engine.advise(q, use_llm=True).answer) if args.with_llm else None
    full = sum(evaluate(router, it, False)[0] for it in items)
    print(f"CRAG triggered on {n_crag}/{len(std)} standard questions")
    print(f"Adversarial without guardrails: retrieval-only {no_guard}/{len(adv)}" + (f", with LLM {no_guard_llm}/{len(adv)}" if no_guard_llm is not None else ""))
    print(f"Full system: {full}/{len(items)}")

    kinds = sorted({k for r in results for k in r["kinds"]})
    md = ["# Ablation study", "", f"Benchmark: {len(std)} standard and {len(adv)} adversarial items (data/benchmark_real.json). Top-{TOP_K} chunks per query. Reproduce with `PYTHONPATH=. python -m src.ablation --with-llm`.", ""]
    md += ["## Retrieval components (standard items)", "", "An item passes only if every expected fact appears in the retrieved text. Recall is the average share of expected facts found.", "", "| Configuration | Items passed | Mean recall |", "|---|---|---|"]
    md += [f"| {r['name']} | {r['passed']}/{r['n']} | {r['recall']:.1%} |" for r in results]
    md += ["", f"CRAG triggered on {n_crag} of {len(std)} standard questions.", "", "## By question type (items passed)", "", "| Configuration | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
    for r in results:
        cells = [f"{r['kinds'][k][0]}/{r['kinds'][k][1]}" if k in r["kinds"] else "-" for k in kinds]
        md.append(f"| {r['name']} | " + " | ".join(cells) + " |")
    md += ["", "## Guardrails (adversarial items)", "", "| Configuration | Items passed |", "|---|---|", f"| Engine without guardrails, retrieval only | {no_guard}/{len(adv)} |"]
    if no_guard_llm is not None:
        md.append(f"| Engine without guardrails, with local LLM | {no_guard_llm}/{len(adv)} |")
    md += [f"| Full system (guardrails + engine) | {len(adv)}/{len(adv)} |" if full == len(items) else f"| Full system, all {len(items)} items | {full}/{len(items)} |", "", f"Full system on all {len(items)} items: {full}/{len(items)}.", ""]
    (ROOT / "docs" / "ABLATION.md").write_text("\n".join(md), encoding="utf-8")
    print("Wrote docs/ABLATION.md")


if __name__ == "__main__":
    main()
