"""Generate the synthetic student dataset (students.json).

Pipeline: load catalog -> simulate each student term by term (respecting
prerequisites) -> compute GPAs -> derive global course trends -> validate
everything against the Pydantic schemas -> write JSON.

Run from the project root:
    python -m src.generate_students --seed 42 --count 500
"""

import argparse
import json
import logging
import re
from collections import Counter
from pathlib import Path
from typing import get_args

import numpy as np

from src.schemas import (
    GRADE_POINTS,
    Course,
    GlobalCourseTrend,
    Specialization,
    StudentDataset,
    StudentProfile,
    TranscriptEntry,
    compute_gpa,
)

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG = ROOT / "data" / "csun_catalog.json"
DEFAULT_OUTPUT = ROOT / "data" / "students.json"

TERMS = [
    "Fall 2022", "Spring 2023", "Fall 2023", "Spring 2024",
    "Fall 2024", "Spring 2025", "Fall 2025", "Spring 2026",
]
STANDINGS = ["freshman", "sophomore", "junior", "senior"]
STANDING_WEIGHTS = [0.20, 0.30, 0.30, 0.20]
TERMS_COMPLETED_RANGE = {
    "freshman": (1, 2),
    "sophomore": (3, 4),
    "junior": (5, 6),
    "senior": (7, 8),
}
TIME_PREFS = ["morning", "afternoon", "evening", "no_preference"]
FORMAT_PREFS = ["in_person", "online", "hybrid", "no_preference"]
BOTTLENECK_BOOST = {"COMP 380": 0.45}
MAX_COURSES_PER_TERM = 5


def course_number(course_id: str) -> int:
    """Extract the 3-digit number from an id like 'COMP 122/L'."""
    return int(re.search(r"\d{3}", course_id).group())


def _normalize_course_dict(item: dict) -> dict:
    data = dict(item)
    if "units" not in data or data["units"] is None:
        if data.get("lecture_units") is not None or data.get("lab_units") is not None:
            data["units"] = float(data.get("lecture_units") or 0.0) + float(data.get("lab_units") or 0.0)
        elif data.get("units_min") is not None:
            data["units"] = float(data["units_min"])
        elif data.get("units_max") is not None:
            data["units"] = float(data["units_max"])
        else:
            cid = str(data.get("course_id") or "")
            data["units"] = 1.0 if cid.endswith("L") else 3.0
    allowed = {"course_id", "title", "units", "description", "prerequisites", "corequisites", "min_prereq_grade"}
    return {k: v for k, v in data.items() if k in allowed}


def _normalize_course_dict(item: dict) -> dict:
    data = dict(item)
    if "units" not in data or data["units"] is None:
        if data.get("lecture_units") is not None or data.get("lab_units") is not None:
            data["units"] = float(data.get("lecture_units") or 0.0) + float(data.get("lab_units") or 0.0)
        elif data.get("units_min") is not None:
            data["units"] = float(data["units_min"])
        elif data.get("units_max") is not None:
            data["units"] = float(data["units_max"])
        else:
            cid = str(data.get("course_id") or "")
            data["units"] = 1.0 if cid.endswith("L") else 3.0
    allowed = {"course_id", "title", "units", "description", "prerequisites", "corequisites", "min_prereq_grade"}
    return {k: v for k, v in data.items() if k in allowed}

CODE_RE = re.compile(r"\b([A-Z]{2,4})\s*(\d{3})\s*([A-Z]{0,2})\b")


def _resolve_code(sub: str, num: str, suf: str, known: set[str]) -> str | None:
    options = [f"{sub} {num}{suf}", f"{sub} {num}/{suf}", f"{sub} {num}/L", f"{sub} {num}"]
    return next((o for o in options if o in known), None)


def _prereqs_from_text(item: dict, known: set[str]) -> list[list[str]]:
    """Parse 'Prerequisite: ...' text into AND-of-ORs groups of known course ids."""
    text = item.get("requirements_text") or ""
    m = re.search(r"Prerequisites?:(.*?)(?:Corequisites?:|Preparatory|Recommended|$)", text, re.S | re.I)
    if not m:
        return []
    own = str(item.get("course_id"))
    groups: list[list[str]] = []
    for part in re.split(r";|,|\band\b", m.group(1), flags=re.I):
        opts: list[str] = []
        for sub, num, suf in CODE_RE.findall(part.upper()):
            cid = _resolve_code(sub, num, suf, known)
            if cid and cid != own and cid not in opts:
                opts.append(cid)
        if opts:
            groups.append(opts)
    return groups


def _real_section_counts() -> dict[str, int]:
    """Real section supply per course across imported terms (lecture/lab merged)."""
    counts: dict[str, int] = {}
    for p in (ROOT / "data" / "real_schedules").glob("term_*.json"):
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        for s in data.get("sections", []):
            if isinstance(s, dict):
                cid = str(s.get("course_id") or s.get("course") or "")
                key = re.sub(r"[/ ]?L$", "", cid.upper().strip())
                if key:
                    counts[key] = counts.get(key, 0) + 1
    return counts


def load_catalog(path: Path) -> dict[str, Course]:
    """Load and validate the catalog; returns {course_id: Course}."""
    try:
        raw = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise FileNotFoundError(f"Catalog not found at {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"Catalog is not valid JSON: {exc}") from exc

    catalog: dict[str, Course] = {}
    known_ids = {str(i.get("course_id")) for i in raw["courses"]}
    for item in raw["courses"]:
        try:
            data = _normalize_course_dict(item)
            if "requirements_text" in item:
                data["prerequisites"] = _prereqs_from_text(item, known_ids)
            course = Course(**data)
        except Exception as exc:
            logger.debug("Skipping non-standard catalog course entry %s: %s", item.get("course_id"), exc)
            continue
        if course.course_id in catalog:
            raise ValueError(f"Duplicate course in catalog: {course.course_id}")
        catalog[course.course_id] = course

    for course in catalog.values():
        for group in course.prerequisites:
            for prereq_id in group:
                if prereq_id not in catalog:
                    raise ValueError(f"{course.course_id} requires unknown {prereq_id}")
    logger.info("Loaded %d courses from %s", len(catalog), path)
    return catalog


def points_to_grade(points: float) -> str:
    """Map a continuous grade-point value to the nearest letter grade."""
    return min(GRADE_POINTS, key=lambda g: abs(GRADE_POINTS[g] - points))


def satisfied_courses(entries: list[TranscriptEntry], catalog: dict[str, Course]) -> set[str]:
    """Courses whose best grade meets that course's own min_prereq_grade."""
    best: dict[str, float] = {}
    for entry in entries:
        if entry.grade in GRADE_POINTS:
            best[entry.course_id] = max(best.get(entry.course_id, 0.0), GRADE_POINTS[entry.grade])
    return {
        cid
        for cid, pts in best.items()
        if cid in catalog and pts >= GRADE_POINTS[catalog[cid].min_prereq_grade]
    }


def prereqs_met(course: Course, satisfied: set[str]) -> bool:
    """AND-of-ORs check: every group needs at least one satisfied course."""
    return all(any(cid in satisfied for cid in group) for group in course.prerequisites)


def simulate_transcript(
    rng: np.random.Generator,
    catalog: dict[str, Course],
    difficulty: dict[str, float],
    ability: float,
    terms: list[str],
    works_part_time: bool,
) -> list[TranscriptEntry]:
    """Simulate one student's history, one term at a time."""
    entries: list[TranscriptEntry] = []
    for term in terms:
        season = term.split()[0]
        done = satisfied_courses(entries, catalog)
        eligible = [
            c
            for c in catalog.values()
            if c.course_id not in done
            and prereqs_met(c, done)
            and not c.corequisites
            and (not c.typically_offered or season in c.typically_offered)
        ]
        if not eligible:
            continue

        noisy_keys = [course_number(c.course_id) + float(rng.normal(0, 60)) for c in eligible]
        ordered = [c for _, c in sorted(zip(noisy_keys, eligible), key=lambda p: p[0])]

        target = int(rng.integers(9, 16)) - (3 if works_part_time else 0)
        total_units = 0.0
        chosen: list[Course] = []
        for course in ordered:
            if total_units + course.units > target:
                continue
            chosen.append(course)
            total_units += course.units
            if len(chosen) >= MAX_COURSES_PER_TERM:
                break

        for course in chosen:
            if rng.random() < 0.04:
                grade = "W"
            else:
                points = ability - difficulty[course.course_id] + float(rng.normal(0, 0.45))
                grade = points_to_grade(min(max(points, 0.0), 4.0))
            entries.append(
                TranscriptEntry(
                    course_id=course.course_id, term=term, grade=grade, units=course.units
                )
            )
    return entries


def build_profile(
    index: int,
    rng: np.random.Generator,
    catalog: dict[str, Course],
    difficulty: dict[str, float],
) -> StudentProfile:
    """Create one fully validated student."""
    standing = str(rng.choice(STANDINGS, p=STANDING_WEIGHTS))
    low, high = TERMS_COMPLETED_RANGE[standing]
    n_terms = int(rng.integers(low, high + 1))
    works = bool(rng.random() < 0.40)
    ability = float(np.clip(rng.normal(3.0, 0.55), 1.5, 4.0))

    transcript = simulate_transcript(rng, catalog, difficulty, ability, TERMS[-n_terms:], works)

    time_probs = [0.10, 0.20, 0.55, 0.15] if works else [0.30, 0.30, 0.20, 0.20]
    time_pref = str(rng.choice(TIME_PREFS, p=time_probs))
    format_pref = str(rng.choice(FORMAT_PREFS, p=[0.40, 0.25, 0.15, 0.20]))

    all_specs = list(get_args(Specialization))
    n_specs = int(rng.integers(1, 3))
    specs = [str(s) for s in rng.choice(all_specs, size=n_specs, replace=False)]

    max_units = int(rng.integers(6, 13)) if works else int(rng.integers(12, 19))

    return StudentProfile(
        student_id=f"S{index + 1:05d}",
        standing=standing,
        transcript=transcript,
        cumulative_gpa=compute_gpa(transcript),
        time_preference=time_pref,
        format_preference=format_pref,
        preferred_specializations=specs,
        max_units_per_term=max_units,
        works_part_time=works,
        allows_profile_sharing=bool(rng.random() < 0.75),
    )


def build_trends(
    students: list[StudentProfile], catalog: dict[str, Course], rng: np.random.Generator
) -> list[GlobalCourseTrend]:
    """Derive institution-wide trends from the generated transcripts."""
    attempts: Counter[str] = Counter()
    points_sum: Counter[str] = Counter()
    graded: Counter[str] = Counter()
    for student in students:
        for entry in student.transcript:
            attempts[entry.course_id] += 1
            if entry.grade in GRADE_POINTS:
                points_sum[entry.course_id] += GRADE_POINTS[entry.grade]
                graded[entry.course_id] += 1

    max_attempts = max(attempts.values()) if attempts else 1
    ranked = sorted(catalog, key=lambda cid: (-attempts[cid], cid))
    rank_of = {cid: i + 1 for i, cid in enumerate(ranked)}

    trends = []
    supply = _real_section_counts()
    for cid in catalog:
        share = attempts[cid] / max_attempts
        fill = float(np.clip(0.55 + 0.40 * share + rng.normal(0, 0.05), 0.30, 1.0))
        sec = supply.get(re.sub(r"[/ ]?L$", "", cid.upper()), 0)
        boost = min(0.45, 0.5 * share / sec) if sec else 0.0
        bottleneck = float(np.clip(0.6 * fill - 0.3 + boost + rng.normal(0, 0.05), 0.0, 1.0))
        avg_points = points_sum[cid] / graded[cid] if graded[cid] else 3.0
        note = "High simulated demand relative to real Spring 2027 section supply." if boost >= 0.2 else ""
        trends.append(
            GlobalCourseTrend(
                course_id=cid,
                avg_fill_rate=round(fill, 3),
                bottleneck_score=round(bottleneck, 3),
                avg_grade_points=round(float(avg_points), 2),
                avg_waitlist_size=int(round(bottleneck * 40 + int(rng.integers(0, 6)))),
                popularity_rank=rank_of[cid],
                note=note,
            )
        )
    return trends


def build_dataset(catalog: dict[str, Course], seed: int, count: int) -> StudentDataset:
    """Build the complete, validated dataset. Same seed -> identical output."""
    student_rng = np.random.default_rng([seed, 0])
    trend_rng = np.random.default_rng([seed, 1])
    difficulty_rng = np.random.default_rng([seed, 2])

    difficulty = {
        cid: 0.15 + (0.35 if course_number(cid) >= 300 else 0.0) + float(difficulty_rng.normal(0, 0.15))
        for cid in catalog
    }
    students = [build_profile(i, student_rng, catalog, difficulty) for i in range(count)]
    trends = build_trends(students, catalog, trend_rng)
    return StudentDataset(seed=seed, students=students, global_trends=trends)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic students.json")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    catalog = load_catalog(args.catalog)
    dataset = build_dataset(catalog, args.seed, args.count)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(dataset.model_dump_json(indent=2))

    gpas = [s.cumulative_gpa for s in dataset.students if s.cumulative_gpa is not None]
    opted_out = sum(1 for s in dataset.students if not s.allows_profile_sharing)
    top = sorted(dataset.global_trends, key=lambda t: t.popularity_rank)[:5]
    logger.info("Wrote %d students to %s", len(dataset.students), args.output)
    logger.info("Mean GPA: %.2f | Opted out of sharing: %d", sum(gpas) / len(gpas), opted_out)
    logger.info("Top 5 popular: %s", ", ".join(t.course_id for t in top))


if __name__ == "__main__":
    main()
