"""Suggest courses that complement the courses a student says they plan to take."""

import json
import re
from collections import Counter
from pathlib import Path

from src.elective_tracks import CATALOG, TEXT_KEYS
from src.electives import TRACKS
from src.interlock import eligibility_from_requirements, norm
from src.mdfmt import md_lines
from src.real_solver import Preferences, base_id, load_term, solve

INTENT = re.compile(r"(complement|go(es)? (along|well)|pair(s|ed)? (well )?with|alongside|what (other|else)|other (classes|courses))", re.I)
PLAN = re.compile(r"(plan(ning)?|going|want|intend|thinking)\s+(to\s+)?(take|enroll|register)|taking|enroll(ing)? in", re.I)
CODE = re.compile(r"\b(COMP|CIT)\s?(\d{3})", re.I)
GENERIC = {"course", "courses", "study", "introduction", "topics", "including", "students", "emphasis", "using", "basic",
           "concepts", "principles", "design", "systems", "computer", "computing", "programming", "applications", "methods"}


def is_complement_request(prompt: str) -> bool:
    return len(CODE.findall(prompt)) >= 1 and bool(INTENT.search(prompt)) and bool(PLAN.search(prompt))


def _text(course: dict) -> str:
    return " ".join(str(course.get(k, "")) for k in TEXT_KEYS).lower()


def _base(course: dict) -> str:
    return base_id(str(course.get("course_id", "")))


def complement_answer(prompt: str, term: str, completed: set[str] | None, catalog_path: Path = CATALOG,
                      term_dir: Path | None = None) -> str:
    planned = list(dict.fromkeys(f"{s.upper()} {n}" for s, n in CODE.findall(prompt)))
    try:
        courses = json.loads(Path(catalog_path).read_text(encoding="utf-8")).get("courses", [])
    except (OSError, ValueError):
        return "I could not read the course catalog data."
    by_base = {}
    for course in courses:
        by_base.setdefault(_base(course), course)
    unknown = [p for p in planned if p not in by_base]
    known = [p for p in planned if p in by_base]
    if not known:
        return f"{', '.join(unknown)} is not in the catalog data I have, so I can't suggest complements. Please check the course numbers."
    words: Counter = Counter()
    for p in known:
        words.update(w for w in re.findall(r"[a-z]{5,}", _text(by_base[p])) if w not in GENERIC)
    keywords = [w for w, _ in words.most_common(12)]
    planned_text = " ".join(_text(by_base[p]) for p in known)
    for spec in TRACKS.values():
        if any(kw in planned_text for kw in spec["keywords"]):
            keywords += [kw for kw in spec["keywords"] if kw not in keywords]
    done = {norm(c) for c in (completed or set())}
    data = load_term(term, term_dir) if term_dir else load_term(term) if term and " " in term else None
    offered = {s.course_id.rstrip("L") if s.component == "LAB" else s.course_id for s in data.sections} if data else None
    same_term, follow_ups = [], []
    for course in courses:
        cid, base = str(course.get("course_id", "")), _base(course)
        if base in known or norm(cid) in done or not base.startswith(("COMP", "CIT")):
            continue
        requirements = str(course.get("requirements_text", ""))
        if any(p in requirements for p in known):
            follow_ups.append(course)
            continue
        score = sum((2 if kw in str(course.get("title", "")).lower() else 0) + (1 if kw in _text(course) else 0) for kw in keywords)
        if not score or (offered is not None and base not in offered):
            continue
        if completed is not None:
            verdict = eligibility_from_requirements(cid, completed, set(known))
            if verdict is not None and not verdict[0]:
                continue
        if data is not None and not any(b.course_id == base for b in solve(data, known + [base], Preferences(), completed).bundles):
            continue
        same_term.append((score, course))
    same_term.sort(key=lambda item: -item[0])
    lines = [f"Courses that complement {', '.join(known)}" + (f" in {term}" if offered is not None else "") + ":"]
    if unknown:
        lines.append(f"{', '.join(unknown)} is not in the catalog data, so it was ignored.")
    if same_term:
        for _, course in same_term[:6]:
            reqs = course.get("requirements_text") or "no prerequisites listed"
            lines.append(f"- {course.get('course_id')} {course.get('title', '')} ({course.get('units_text', '?')} units) | Catalog requirements: {reqs}")
        lines.append("These match the topics of your planned courses by catalog title and description" +
                     (", are offered this term, and have a section that doesn't overlap your planned classes." if offered is not None else "."))
    else:
        lines.append("I found no other offered course that matches and fits around your planned classes.")
    if follow_ups:
        lines.append("Natural next steps that need your planned courses finished first (take them in a later term):")
        for course in sorted(follow_ups, key=lambda c: str(c.get("course_id")))[:5]:
            lines.append(f"- {course.get('course_id')} {course.get('title', '')}")
    if completed is None:
        lines.append("Prerequisites were not checked against a transcript; verify them yourself.")
    return md_lines(lines)
