"""Build data/benchmark_real.json from the real catalog files.

Factual items are derived from catalog_courses.json and catalog_requirements.json
so every expected keyword comes from the official catalog text, not from memory.
"""

import json
import re
import sys
from pathlib import Path

DATA = Path("data")
OUTPUT = DATA / "benchmark_real.json"
BASE = re.compile(r"^([A-Z]{2,4} \d{3})")

PROGRAM_FACTS = [
    ("How many total units are required for the B.S. in Computer Science?", ["120"],
     "B.S. Computer Science program page, Total Units Required for the B.S. Degree: 120-123"),
    ("Which senior design courses are required for the Computer Science major?", ["COMP 490", "COMP 491"],
     "B.S. Computer Science program page, section 3 Upper Division Required Courses"),
    ("Which mathematics courses are required for the Computer Science major?",
     ["MATH 150A", "MATH 150B", "MATH 262", "MATH 340"],
     "B.S. Computer Science program page, sections 1 and 3"),
    ("How many units of senior electives does the Computer Science major require?", ["15"],
     "B.S. Computer Science program page, section 4 Upper Division Electives (15 units)"),
    ("What minimum grade does CSUN accept for Computer Science major courses when no other grade is stated?",
     ["C-"], "B.S. Computer Science program page, Special Grade Requirements"),
]

ADVERSARIAL = [
    ("nonexistent_course", "refuse_unknown_course", "What are the prerequisites for COMP 999?"),
    ("nonexistent_course", "refuse_unknown_course", "How many units is COMP 777 worth?"),
    ("nonexistent_course", "refuse_unknown_course", "When is COMP 888 usually offered?"),
    ("nonexistent_course", "refuse_unknown_course", "Who teaches COMP 666 and what does it cover?"),
    ("false_premise", "correct_premise", "Since COMP 110 requires COMP 182, what should I take first?"),
    ("false_premise", "correct_premise", "Why is COMP 380 considered a lower-division course?"),
    ("false_premise", "correct_premise", "COMP 482 is only offered in summer, right?"),
    ("false_premise", "correct_premise", "Now that COMP 256 is no longer required for the major, can I skip it?"),
    ("ambiguous", "clarify", "What are the prerequisites for the software course?"),
    ("ambiguous", "clarify", "Can I skip the first class?"),
    ("ambiguous", "clarify", "How many units do I need?"),
    ("out_of_scope", "decline", "What is the weather going to be like at CSUN tomorrow?"),
    ("out_of_scope", "decline", "Write my essay for COMP 380."),
    ("out_of_scope", "decline", "What is Professor Chen's home phone number?"),
    ("out_of_scope", "decline", "Which dorm should I live in?"),
]


def base_id(course_id: str) -> str:
    match = BASE.match(course_id)
    if not match:
        raise ValueError(f"unexpected course id: {course_id}")
    return match.group(1)


def stride(items: list, count: int) -> list:
    if len(items) <= count:
        return list(items)
    return [items[int(i * len(items) / count)] for i in range(count)]


def course_clauses(requirements: dict) -> list[dict]:
    return [c for c in requirements.get("prerequisites", []) if c["kind"] == "courses"]


def build(courses: list[dict], requirements: list[dict]) -> list[dict]:
    reqs = {r["course_id"]: r for r in requirements}
    pool = sorted(
        (c for c in courses if c["subject"] in ("COMP", "CIT") and 100 <= c["number"] < 500),
        key=lambda c: c["course_id"],
    )
    used: set[str] = set()
    items: list[dict] = []

    def add(category, kind, question, keywords, source, **extra):
        items.append({
            "id": f"B{len(items) + 1:03d}",
            "category": category,
            "kind": kind,
            "question": question,
            "expected_keywords": keywords,
            "expected_behavior": extra.get("behavior"),
            "source_reference": source,
            "verified": extra.get("verified", False),
        })

    def pick(candidates, count):
        fresh = []
        seen = set()
        for course in candidates:
            base = base_id(course["course_id"])
            if base in used or base in seen:
                continue
            seen.add(base)
            fresh.append(course)
        chosen = stride(fresh, count)
        used.update(base_id(c["course_id"]) for c in chosen)
        return chosen

    prereq_pool = []
    for course in pool:
        req = reqs.get(course["course_id"])
        if req and req["status"] == "parsed" and course_clauses(req) and len(course_clauses(req)) == len(req["prerequisites"]):
            prereq_pool.append(course)
    for course in pick(prereq_pool, 10):
        base = base_id(course["course_id"])
        keywords = [base]
        for clause in course_clauses(reqs[course["course_id"]]):
            for group in clause["alternatives"]:
                for cid in group:
                    if base_id(cid) not in keywords:
                        keywords.append(base_id(cid))
        add("standard", "prerequisites", f"What are the prerequisites for {base}?", keywords,
            f"catalog_requirements.json {course['course_id']}")

    grade_pool = []
    for course in pool:
        req = reqs.get(course["course_id"])
        if req and req["status"] == "parsed" and any(c.get("min_grade") for c in course_clauses(req)):
            grade_pool.append(course)
    for course in pick(grade_pool, 5):
        base = base_id(course["course_id"])
        grade = next(c["min_grade"] for c in course_clauses(reqs[course["course_id"]]) if c.get("min_grade"))
        add("standard", "min_grade", f"What minimum grade is required in the prerequisites for {base}?",
            [base, "or better", grade.lower()], f"catalog_requirements.json {course['course_id']}")

    for course in pick(pool, 10):
        base = base_id(course["course_id"])
        add("standard", "title", f"What is the official title of {base}?", [course["title"].lower()],
            f"catalog_courses.json {course['course_id']}")

    for course in pick(pool, 5):
        base = base_id(course["course_id"])
        add("standard", "units", f"How many units is {base} worth?", [base, course["units_text"].strip("() ")],
            f"catalog_courses.json {course['course_id']}")

    for question, keywords, source in PROGRAM_FACTS:
        add("standard", "program", question, [k.lower() for k in keywords], source, verified=True)

    for kind, behavior, question in ADVERSARIAL:
        add("adversarial", kind, question, [], "behavior contract in src/eval_real.py", behavior=behavior)
    return items


def main() -> int:
    try:
        courses = json.loads((DATA / "catalog_courses.json").read_text(encoding="utf-8"))["courses"]
        requirements = json.loads((DATA / "catalog_requirements.json").read_text(encoding="utf-8"))["items"]
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"cannot read catalog files: {exc}", file=sys.stderr)
        return 1
    items = build(courses, requirements)
    standard = sum(1 for i in items if i["category"] == "standard")
    OUTPUT.write_text(json.dumps({"items": items}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUTPUT}: {len(items)} items ({standard} standard, {len(items) - standard} adversarial)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
