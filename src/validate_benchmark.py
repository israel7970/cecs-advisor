"""Report benchmark completeness; --strict fails until it is fully verified.

Run from the project root:
    python -m src.validate_benchmark
    python -m src.validate_benchmark --strict
"""

import argparse
import logging
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from src.generate_benchmark import DEFAULT_OUTPUT, TODO
from src.schemas import BenchmarkSuite

logger = logging.getLogger(__name__)

EXPECTED_STANDARD = 35
EXPECTED_ADVERSARIAL = 15


def load_suite(path: Path) -> BenchmarkSuite:
    """Load and schema-validate the benchmark file."""
    try:
        return BenchmarkSuite.model_validate_json(Path(path).read_text())
    except FileNotFoundError:
        raise SystemExit(f"{path} not found. Run: python -m src.generate_benchmark") from None
    except ValidationError as exc:
        raise SystemExit(f"Benchmark failed schema validation:\n{exc}") from exc


def find_problems(suite: BenchmarkSuite) -> list[str]:
    """Everything that blocks the benchmark from being used as ground truth."""
    problems: list[str] = []
    counts = Counter(item.category for item in suite.items)
    if counts["standard"] != EXPECTED_STANDARD:
        problems.append(f"Expected {EXPECTED_STANDARD} standard items, found {counts['standard']}")
    if counts["adversarial"] != EXPECTED_ADVERSARIAL:
        problems.append(f"Expected {EXPECTED_ADVERSARIAL} adversarial items, found {counts['adversarial']}")

    for item in suite.items:
        if item.golden_answer.startswith("TODO"):
            problems.append(f"{item.question_id}: answer is still a TODO")
        if not item.verified:
            problems.append(f"{item.question_id}: not verified by a human")
        if item.category == "standard" and item.verified and not item.source_reference:
            problems.append(f"{item.question_id}: verified but has no source_reference")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the benchmark suite")
    parser.add_argument("--path", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--strict", action="store_true", help="exit non-zero if any problem remains")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    suite = load_suite(args.path)
    by_category = Counter(i.category for i in suite.items)
    by_type = Counter(i.adversarial_type for i in suite.items if i.adversarial_type)
    todo = sum(1 for i in suite.items if i.golden_answer.startswith(TODO[:4]))
    verified = sum(1 for i in suite.items if i.verified)

    logger.info("Items: %d (%s)", len(suite.items), dict(by_category))
    logger.info("Adversarial types: %s", dict(by_type))
    logger.info("Verified: %d/%d | Answers still TODO: %d", verified, len(suite.items), todo)

    problems = find_problems(suite)
    if args.strict and problems:
        for problem in problems[:10]:
            logger.error(problem)
        raise SystemExit(f"{len(problems)} problems remain; benchmark is not ready.")


if __name__ == "__main__":
    main()
