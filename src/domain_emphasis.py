"""Help CIT students understand and choose a Domain Emphasis (CIT B.S. program page, 2026-2027 catalog)."""

import re

from src.elective_tracks import CATALOG, TRACKS, eligible_courses, format_courses, rank_courses
from src.electives import detect_track
from src.interlock import norm
from src.mdfmt import md_lines
from src.real_solver import Preferences, describe, load_term, solve

TRIGGER = re.compile(r"domain emphasis|emphasis package", re.I)
SCHEDULE = re.compile(r"\b(schedule|timetable|sections?|build)\b", re.I)
SOURCE = "https://catalog.csun.edu/academics/comp/programs/bs-computer-information-technology/"


def is_domain_request(prompt: str) -> bool:
    return bool(TRIGGER.search(prompt))


def _units(text: str) -> float:
    return sum(float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(text or "0")))


def progress(completed: set[str] | None, catalog_path=CATALOG) -> tuple[float, list[str]]:
    done = {norm(c) for c in (completed or set())}
    total, used = 0.0, []
    for course in eligible_courses("Information Technology", catalog_path):
        if norm(str(course.get("course_id", ""))) in done:
            total += _units(course.get("units_text"))
            used.append(str(course.get("course_id")))
    return total, used


def explain(completed: set[str] | None, major: str | None, catalog_path=CATALOG) -> list[str]:
    lines = []
    if major == "Computer Science":
        lines.append("The Domain Emphasis is a requirement of the Computer Information Technology (CIT) B.S., not the CS B.S. "
                     "Here is how it works for CIT:")
    lines += [
        "The CIT Domain Emphasis (15-18 units) is meant to give you in-depth study of a subject that uses computing in a substantive way, "
        "so you can work with people from other disciplines. You choose one of three options:",
        "- Option 1, a CSUN minor: at least 18 units, and it cannot be a minor in Computer Science or Information Systems. "
        "Some minor courses can also count toward GE or the major.",
        "- Option 2, a Domain Emphasis Package: 15 units built with your faculty advisor, focused on one IT or application domain, with "
        "at most 6 lower-division units and no overlap with GE courses. The department chair must approve it before you enroll in any course in it.",
        "- Option 3, upper-division electives: 15 units of 300-, 400- or 500-level CS and/or CIT courses with prerequisites met. "
        "Excluded: COMP 300, 482, 484, 485, 490/L, 491/L, 492, 494, 499, 502, 505 and CIT 360/L, 384/L, 425/L, 480/L, 481/L. "
        "Up to 6 units of COMP 488/CIT 488 can count.",
        "How to choose:",
        "- Pick Option 3 if you want the simplest path and more depth in computing (security, software, data, AI, graphics).",
        "- Pick Option 1 if a second field excites you (for example business, health, art or science) and you want a credential in it; "
        "check the catalog's minors list, and note a minor is 18 units.",
        "- Pick Option 2 if no existing minor fits and you can design a coherent 15-unit domain with your advisor, and you can wait for chair approval before enrolling.",
        "Tell me your interests (for example security, AI, web, data or games) and I will list matching Option 3 courses.",
    ]
    total, used = progress(completed, catalog_path) if completed is not None else (0.0, [])
    if completed is not None:
        lines.append(f"Option 3 progress from your transcript: {total:g} of 15 units" + (f" ({', '.join(used)})." if used else "."))
    lines.append(f"Source: {SOURCE}")
    return lines


def domain_answer(prompt: str, term: str, completed: set[str] | None, major: str | None, catalog_path=CATALOG,
                  max_units: float | None = None) -> str:
    lines = explain(completed, major, catalog_path)
    track = detect_track(prompt + " electives") if not detect_track(prompt) else detect_track(prompt)
    if track is None:
        for name, spec in TRACKS.items():
            if spec["query"].search(prompt.lower()):
                track = name
    if track is None:
        return md_lines(lines)
    ranked = rank_courses("Information Technology", TRACKS[track]["keywords"], completed, limit=8, catalog_path=catalog_path)
    lines.append(f"Option 3 courses that fit the {track} interest (2026-2027 catalog):")
    lines += format_courses(ranked, completed) or ["- I found no matching catalog courses."]
    data = load_term(term) if term and " " in term else None
    if SCHEDULE.search(prompt) and data is not None and ranked:
        offered = {s.course_id for s in data.sections}
        picks = [str(c.get("course_id")).replace("/L", "") for _, c in ranked if str(c.get("course_id")).replace("/L", "") in offered][:5]
        if picks:
            remaining = max(15 - progress(completed, catalog_path)[0], 0) if completed is not None else 15
            result = solve(data, picks, Preferences(), completed, max_units)
            lines.append(f"Schedule from those courses offered in {term} (you need {remaining:g} more units for Option 3):")
            lines.append("```\n" + describe(result) + "\n```")
        else:
            lines.append(f"None of those courses are offered in {term} in the imported class search data.")
    if completed is None:
        lines.append("Prerequisites were not checked against a transcript; verify them yourself.")
    return md_lines(lines)
