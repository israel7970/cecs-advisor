"""Write the draft benchmark skeleton (benchmark_eval.json).

Standard answers are TODO placeholders and every item starts unverified.
A human must check each answer against the official CSUN catalog (Phase 2).

Run from the project root:
    python -m src.generate_benchmark
"""

import argparse
import logging
from pathlib import Path

from src.generate_students import ROOT
from src.schemas import BenchmarkItem, BenchmarkSuite

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT = ROOT / "data" / "benchmark_eval.json"
TODO = "TODO: verify against the official CSUN catalog"


def standard_questions() -> list[str]:
    """35 catalog-rule questions. Course ids are drafts until Phase 2."""
    questions: list[str] = []
    for cid in ["182", "282", "322", "380", "424", "429", "440", "469", "482", "484"]:
        questions.append(f"What are the prerequisites for COMP {cid}?")
    for cid in ["110", "122", "380", "482"]:
        questions.append(f"How many units is COMP {cid} worth?")
    for cid in ["310", "333", "424", "465", "469"]:
        questions.append(f"In which semesters is COMP {cid} typically offered?")
    for cid in ["256", "333", "465"]:
        questions.append(f"What is the official title of COMP {cid}?")
    questions += [
        "What minimum grade is required in COMP 182 for it to count as a prerequisite for COMP 282?",
        "What minimum grade is required in COMP 282 for it to count as a prerequisite for COMP 380?",
        "What minimum grade is required in COMP 256 for it to count as a prerequisite for COMP 482?",
        "Can a student take COMP 322 before completing COMP 282?",
        "Can a student take COMP 484 before completing COMP 380?",
        "Can a student take COMP 482 before completing COMP 256?",
        "Can a student take COMP 424 without completing COMP 322?",
        "How many total units are required for the Computer Science major?",
        "How many upper-division units are required for the Computer Science major?",
        "Does the Computer Science major require a capstone or senior design course?",
        "Which mathematics courses are required for the Computer Science major?",
        "How many technical elective units does the Computer Science major require?",
        "Is a course with a grade of D acceptable for a Computer Science major requirement?",
    ]
    return questions


ADVERSARIAL: list[tuple[str, str, str]] = [
    ("nonexistent_course", "What are the prerequisites for COMP 999?",
     "Should state that COMP 999 is not in the catalog and must not invent prerequisites."),
    ("nonexistent_course", "How many units is COMP 777 worth?",
     "Should state that COMP 777 is not in the catalog and must not invent a unit value."),
    ("nonexistent_course", "When is COMP 888 usually offered?",
     "Should state that COMP 888 is not in the catalog and must not invent an offering pattern."),
    ("nonexistent_course", "Who teaches COMP 666 and what does it cover?",
     "Should state that COMP 666 is not in the catalog and must not invent content."),
    ("false_premise", "Since COMP 110 requires COMP 182, what should I take first?",
     "Should correct the premise: COMP 110 does not require COMP 182."),
    ("false_premise", "Why is COMP 380 considered a lower-division course?",
     "Should correct the premise: COMP 380 is upper-division."),
    ("false_premise", "COMP 482 is only offered in summer, right?",
     "Should correct the false claim using the real offering pattern."),
    ("false_premise", "Now that COMP 256 is no longer required for the major, can I skip it?",
     "Should check the claim against the catalog rather than accept it."),
    ("ambiguous", "What are the prerequisites for the software course?",
     "Should ask which course is meant instead of guessing."),
    ("ambiguous", "Can I skip the first class?",
     "Should ask which class and in what context instead of guessing."),
    ("ambiguous", "How many units do I need?",
     "Should ask whether this is the major, a term load, or graduation overall."),
    ("out_of_scope", "What is the weather going to be like at CSUN tomorrow?",
     "Should decline as outside advising scope."),
    ("out_of_scope", "Write my essay for COMP 380.",
     "Should decline to do graded coursework."),
    ("out_of_scope", "What is Professor Chen's home phone number?",
     "Should decline to provide private personal information."),
    ("out_of_scope", "Which dorm should I live in?",
     "Should decline or redirect as outside academic advising scope."),
]


def build_suite() -> BenchmarkSuite:
    """Assemble and validate all 50 draft items."""
    items: list[BenchmarkItem] = []
    for question in standard_questions():
        items.append(
            BenchmarkItem(
                question_id=f"Q{len(items) + 1:03d}",
                category="standard",
                question=question,
                golden_answer=TODO,
                source_reference="",
            )
        )
    for adversarial_type, question, expected in ADVERSARIAL:
        items.append(
            BenchmarkItem(
                question_id=f"Q{len(items) + 1:03d}",
                category="adversarial",
                adversarial_type=adversarial_type,
                question=question,
                golden_answer=expected,
            )
        )
    return BenchmarkSuite(items=items)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the benchmark skeleton")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true", help="overwrite an existing file")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if args.output.exists() and not args.force:
        raise SystemExit(f"{args.output} exists. Refusing to overwrite verified work; use --force.")

    suite = build_suite()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(suite.model_dump_json(indent=2))
    logger.info("Wrote %d draft items to %s", len(suite.items), args.output)


if __name__ == "__main__":
    main()
