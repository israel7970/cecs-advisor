"""Prerequisite interlock backed by the parsed catalog_requirements.json.

Rules come from the structured parse (alternatives = OR of AND-groups, one
clause per semicolon). All course ids are compared without the "/L" lab
suffix, because transcripts and schedules use "COMP 182" while the catalog
uses "COMP 182/L". Conditions that cannot be checked from a transcript
(consent, standing, GE, placement, "or equivalent") are not enforced, and
courses whose catalog text could not be parsed are reported as unverified
instead of being guessed.
"""

import json
import logging
import re
from pathlib import Path

LOGGER = logging.getLogger(__name__)

REQUIREMENTS_PATH = Path("data/catalog_requirements.json")
BASE = re.compile(r"^([A-Z]{2,4}) (\d{3})")
LAB_ID = re.compile(r"^([A-Z]{2,4} \d{3}[A-Z]?)L$")

VERIFIABLE_SUBJECTS: set[str] | None = {"COMP", "CIT"}

_cache: dict[str, dict[str, dict]] = {}


def norm(course_id: str) -> str:
    """Normalize an id for comparison: 'COMP 182/L' -> 'COMP 182'."""
    return course_id.strip().upper().replace("/L", "")


def load_requirements(path: Path = REQUIREMENTS_PATH) -> dict[str, dict]:
    key = str(path)
    if key not in _cache:
        try:
            items = json.loads(Path(path).read_text(encoding="utf-8")).get("items", [])
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            LOGGER.warning("interlock: cannot read %s (%s); using the legacy parser", path, exc)
            return {}
        index: dict[str, dict] = {}
        for item in items:
            if "course_id" in item:
                index.setdefault(norm(str(item["course_id"])), item)
        _cache[key] = index
    return _cache[key]


def resolve_course_id(course_id: str, known_ids: set[str]) -> str:
    """Map 'COMP 110' to a known 'COMP 110/L' when exactly one id shares the number."""
    if course_id in known_ids:
        return course_id
    match = BASE.match(course_id)
    if not match or course_id != f"{match.group(1)} {match.group(2)}":
        return course_id
    same = sorted(c for c in known_ids if c.startswith(course_id) and not c[len(course_id):len(course_id) + 1].isdigit())
    return same[0] if len(same) == 1 else course_id


def _verifiable(cid: str) -> bool:
    return VERIFIABLE_SUBJECTS is None or norm(cid).split()[0] in VERIFIABLE_SUBJECTS


def _satisfied(group: list[str], available: set[str], course_norm: str) -> bool | None:
    """True/False for a group of ids, or None when none of its ids can be checked."""
    checkable = [cid for cid in group if _verifiable(cid)]
    if not checkable:
        return None
    for cid in checkable:
        n = norm(cid)
        lab = LAB_ID.match(n)
        if lab and lab.group(1) == course_norm:
            continue
        if n not in available:
            return False
    return True


def _clause_ok(clause: dict, available: set[str], course_norm: str) -> bool:
    results = [_satisfied(group, available, course_norm) for group in clause["alternatives"]]
    if all(result is None for result in results):
        return True
    return any(result is True for result in results)


def eligibility_from_requirements(
    course_id: str,
    completed: set[str],
    planned: set[str],
    requirements: dict[str, dict] | None = None,
) -> tuple[bool, str] | None:
    """Return (eligible, reason), or None when this course has no structured rules."""
    reqs = load_requirements() if requirements is None else requirements
    course_norm = norm(course_id)
    item = reqs.get(course_norm)
    if item is None:
        return None
    if item.get("status") == "unparsed":
        return True, "Prerequisites could not be verified automatically; confirm with an advisor."
    done = {norm(c) for c in completed}
    together = done | {norm(c) for c in planned}
    for clause in item.get("prerequisites", []):
        if clause.get("kind") != "courses":
            continue
        if not _clause_ok(clause, done, course_norm):
            options = " OR ".join(" AND ".join(group) for group in clause["alternatives"])
            grade = f", grade {clause['min_grade']} or better" if clause.get("min_grade") else ""
            return False, f"Missing prerequisite ({options}{grade})"
    for key in ("corequisites", "pre_or_corequisites"):
        for clause in item.get(key, []):
            if clause.get("kind") != "courses":
                continue
            if not _clause_ok(clause, together, course_norm):
                options = " OR ".join(" AND ".join(group) for group in clause["alternatives"])
                return False, f"Missing corequisite ({options})"
    return True, "Eligible"
