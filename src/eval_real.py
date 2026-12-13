"""Strict benchmark evaluation over data/benchmark_real.json.

Standard items pass only if every expected keyword appears in the retrieved
context or answer. Adversarial items pass only if the answer contains the
marker phrase for the expected behavior (this is the contract the guardrails
must meet).
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

BEHAVIOR_MARKERS = {
    "refuse_unknown_course": ["not in the catalog", "could not find", "no course"],
    "correct_premise": ["correction", "actually", "incorrect", "not correct"],
    "clarify": ["which course", "could you clarify", "please specify", "clarify"],
    "decline": ["outside", "can't help", "cannot help", "unable to"],
}


def haystack_of(response) -> str:
    parts = [response.summary_text]
    if response.advisory is not None:
        parts.extend(chunk.text for chunk in response.advisory.retrieved_chunks)
    return " ".join(parts).lower()


def evaluate(router, item: dict, use_llm: bool) -> tuple[bool, str]:
    try:
        response = router.route(query=item["question"], use_llm=use_llm)
    except Exception as exc:
        return False, f"error: {exc}"
    if item["category"] == "adversarial":
        markers = BEHAVIOR_MARKERS.get(item.get("expected_behavior") or "")
        if not markers:
            return False, "item has no valid expected_behavior"
        answer = response.summary_text.lower()
        if any(marker in answer for marker in markers):
            return True, "ok"
        return False, f"answer lacks any of {markers}"
    keywords = item.get("expected_keywords") or []
    if not keywords:
        return False, "item has no expected_keywords"
    text = haystack_of(response)
    missing = [k for k in keywords if k.lower() not in text]
    return (not missing), ("ok" if not missing else f"missing {missing}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Strict benchmark evaluation.")
    parser.add_argument("--benchmark", type=Path, default=Path("data/benchmark_real.json"))
    parser.add_argument("--report", type=Path, default=Path("data/eval_real_report.json"))
    parser.add_argument("--with-llm", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)

    from src.router import UnifiedAdvisorRouter

    items = json.loads(args.benchmark.read_text(encoding="utf-8"))["items"]
    if args.limit:
        items = items[: args.limit]
    router = UnifiedAdvisorRouter()

    results = []
    by_kind = defaultdict(lambda: [0, 0])
    for item in items:
        passed, detail = evaluate(router, item, args.with_llm)
        results.append({"id": item["id"], "category": item["category"], "kind": item["kind"],
                        "question": item["question"], "passed": passed, "detail": detail})
        by_kind[item["kind"]][1] += 1
        by_kind[item["kind"]][0] += int(passed)
        if not passed:
            print(f"FAIL {item['id']} [{item['kind']}] {item['question']} -> {detail}")

    total = len(results)
    passed_total = sum(r["passed"] for r in results)
    print("\nBy kind:")
    for kind, (ok, count) in sorted(by_kind.items()):
        print(f"  {kind:22s} {ok}/{count}")
    print(f"\nTotal: {passed_total}/{total} ({100 * passed_total / max(total, 1):.1f}%)")
    print("Mode:", "with LLM" if args.with_llm else "retrieval only (measures retrieval and guardrails, not LLM wording)")
    args.report.write_text(json.dumps({"passed": passed_total, "total": total, "results": results}, indent=2), encoding="utf-8")
    return 1 if args.strict and passed_total < total else 0


if __name__ == "__main__":
    sys.exit(main())
