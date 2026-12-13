"""Catalog-based elective recommendations for the CS and CIT majors.

Courses come only from data/catalog_courses.json and are filtered by each program page's elective rules
(2026-2027). Ranking is by keyword matches in the catalog title and description. The language model never
picks the courses.
"""

import json
import logging
import re
from pathlib import Path

from src.electives import TRACKS, detect_track
from src.interlock import eligibility_from_requirements, norm
from src.mdfmt import md_lines

LOGGER = logging.getLogger(__name__)
CATALOG = Path("data/catalog_courses.json")

RULES = {
    "Computer Science": {
        "label": "Computer Science B.S. senior electives",
        "subjects": {"COMP"}, "levels": (400, 500),
        "excluded": {"COMP": {482, 490, 491, 492, 494, 499, 502, 505}},
        "note": "",
    },
    "Information Technology": {
        "label": "Computer Information Technology B.S. upper-division electives",
        "subjects": {"COMP", "CIT"}, "levels": (300, 400, 500),
        "excluded": {"COMP": {300, 482, 484, 485, 490, 491, 492, 494, 499, 502, 505}, "CIT": {360, 384, 425, 480, 481}},
        "note": ("The CIT Domain Emphasis can also be met with an 18-unit minor outside CS and Information Systems, or an "
                 "approved 15-unit package; 15 units of upper-division CS/CIT electives is the third option. "
                 "Up to 6 units of COMP 488/CIT 488 can count."),
    },
}
TEXT_KEYS = ("title", "description", "catalog_description", "summary")


def program_for(prompt: str, major: str | None) -> str:
    lower = prompt.lower()
    if re.search(r"\bcit\b|information technology", lower):
        return "Information Technology"
    if re.search(r"computer science|\bcs\b", lower):
        return "Computer Science"
    return major if major in RULES else "Computer Science"


def _number(course: dict) -> int | None:
    match = re.search(r"\d{3}", str(course.get("number") or course.get("course_id", "")))
    return int(match.group()) if match else None


def eligible_courses(program: str, catalog_path: Path = CATALOG) -> list[dict]:
    rules = RULES[program]
    try:
        courses = json.loads(Path(catalog_path).read_text(encoding="utf-8")).get("courses", [])
    except (OSError, ValueError):
        LOGGER.warning("cannot read %s", catalog_path)
        return []
    seen, result = set(), []
    for course in courses:
        subject, number = str(course.get("subject", "")), _number(course)
        if subject not in rules["subjects"] or number is None or number // 100 * 100 not in rules["levels"]:
            continue
        if number in rules["excluded"].get(subject, set()):
            continue
        key = f"{subject} {number}"
        if key not in seen:
            seen.add(key)
            result.append(course)
    return result


def rank_courses(program: str, keywords: list[str], completed: set[str] | None, limit: int = 6,
                 catalog_path: Path = CATALOG) -> list[tuple[int, dict]]:
    done = {norm(c) for c in (completed or set())}
    ranked = []
    for course in eligible_courses(program, catalog_path):
        if norm(str(course.get("course_id", ""))) in done:
            continue
        title = str(course.get("title", "")).lower()
        body = " ".join(str(course.get(k, "")) for k in TEXT_KEYS[1:]).lower()
        score = sum((2 if kw in title else 0) + (1 if kw in body else 0) for kw in keywords)
        if score:
            ranked.append((score, course))
    ranked.sort(key=lambda item: (-item[0], _number(item[1]) or 0))
    return ranked[:limit]


def format_courses(ranked: list[tuple[int, dict]], completed: set[str] | None) -> list[str]:
    lines = []
    for _, course in ranked:
        cid = str(course.get("course_id"))
        line = f"- {cid} {course.get('title', '')} ({course.get('units_text', '?')} units)"
        reqs = course.get("requirements_text") or "no prerequisites listed"
        line += f" | Catalog requirements: {reqs}"
        if completed is not None:
            verdict = eligibility_from_requirements(cid, completed, set())
            if verdict is not None and not verdict[0]:
                line += f" | Not yet eligible: {verdict[1]}"
        lines.append(line)
    return lines


def recommend_for_track(prompt: str, completed: set[str] | None, major: str | None,
                        catalog_path: Path = CATALOG) -> str | None:
    track = detect_track(prompt)
    if track is None:
        return None
    program = program_for(prompt, major)
    ranked = rank_courses(program, TRACKS[track]["keywords"], completed, catalog_path=catalog_path)
    if not ranked:
        return f"I found no {program} electives in the catalog data that match the {track} track."
    lines = [f"{RULES[program]['label']} for the {track} track (2026-2027 catalog):", *format_courses(ranked, completed)]
    if RULES[program]["note"]:
        lines.append(RULES[program]["note"])
    if completed is None:
        lines.append("Prerequisites were not checked against a transcript; verify that you meet each course's requirements.")
    else:
        lines.append("Courses already on your transcript are left out.")
    return md_lines(lines)
