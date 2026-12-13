"""Deterministic elective-track recommender for the B.S. in Computer Science.

Eligible electives follow the program page rule (2026-2027): 400- or 500-level
COMP courses, except the excluded list below, which was copied from the page
text "(not COMP 482, 490/L, 491/L, 492, 494, 499, 502, or 505)". Courses are
ranked by track keywords found in the catalog title and description, and each
is shown with its real catalog requirements. The language model never picks
the courses.
"""

import json
import logging
import re
from pathlib import Path

from src.interlock import eligibility_from_requirements, norm

LOGGER = logging.getLogger(__name__)

EXCLUDED_NUMBERS = {482, 490, 491, 492, 494, 499, 502, 505}
LEVELS = (400, 500)
TRACKS = {
    "AI / machine learning": {
        "query": re.compile(r"\b(ai|ml|artificial intelligence|machine learning|deep learning|data science|robotics)\b"),
        "keywords": [
            "machine learning", "artificial intelligence", "deep learning", "neural", "data mining",
            "natural language", "computer vision", "generative", "reinforcement", "big data",
            "data science", "robotics", "pattern recognition", "intelligent", "knowledge",
        ],
    },
    "security / networking": {
        "query": re.compile(r"\b(security|cybersecurity|cyber|networking|networks?)\b"),
        "keywords": ["security", "cryptograph", "network", "cyber", "forensic", "privacy"],
    },
    "software engineering": {
        "query": re.compile(r"\b(software engineering|software development|web development|mobile)\b"),
        "keywords": ["software", "web", "mobile", "agile", "testing", "development", "user interface"],
    },
    "graphics / games": {
        "query": re.compile(r"\b(games?|gaming|graphics|animation|virtual reality|vr)\b"),
        "keywords": ["graphics", "game", "animation", "virtual", "visual", "interactive", "rendering"],
    },
    "databases / data": {
        "query": re.compile(r"\b(database|databases|data management|data engineering)\b"),
        "keywords": ["database", "data management", "data warehouse", "big data", "information retrieval"],
    },
}


def detect_track(query: str) -> str | None:
    lower = query.lower()
    if not re.search(r"elective|track|specializ|concentrat|what (courses|classes) should i take", lower):
        return None
    for name, spec in TRACKS.items():
        if spec["query"].search(lower):
            return name
    return None


class ElectiveAdvisor:
    def __init__(
        self,
        catalog_path: Path = Path("data/catalog_courses.json"),
        requirements_path: Path = Path("data/catalog_requirements.json"),
    ) -> None:
        try:
            self.courses = json.loads(Path(catalog_path).read_text(encoding="utf-8")).get("courses", [])
            items = json.loads(Path(requirements_path).read_text(encoding="utf-8")).get("items", [])
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            LOGGER.warning("electives: cannot load catalog data (%s); recommender disabled", exc)
            self.courses, items = [], []
        self.requirements = {norm(str(i["course_id"])): i for i in items if "course_id" in i}

    def candidates(self, track: str) -> list[tuple[int, dict]]:
        keywords = TRACKS[track]["keywords"]
        scored = []
        for course in self.courses:
            if course.get("subject") != "COMP":
                continue
            number = int(course.get("number", 0))
            if not any(level <= number < level + 100 for level in LEVELS) or number in EXCLUDED_NUMBERS:
                continue
            title = str(course.get("title", "")).lower()
            description = str(course.get("description", "")).lower()
            score = sum(3 for k in keywords if k in title) + sum(1 for k in keywords if k in description)
            if score > 0:
                scored.append((score, course))
        scored.sort(key=lambda pair: (-pair[0], pair[1]["course_id"]))
        return scored

    def recommend(self, query: str, completed: set[str] | None = None, limit: int = 6) -> str | None:
        track = detect_track(query)
        if track is None or not self.courses:
            return None
        done = {norm(c) for c in (completed or set())}
        picks = [(s, c) for s, c in self.candidates(track) if norm(c["course_id"]) not in done][:limit]
        header = (
            f"Computer Science senior electives for the {track} track (2026-2027 catalog). "
            "Electives must be 400- or 500-level COMP courses, excluding COMP 482, 490/L, 491/L, 492, 494, "
            "499, 502 and 505; you need 15 units. Ranked by how closely the catalog title and description "
            "match the track:"
        )
        if not picks:
            return header + "\n\nNo matching courses were found in the catalog data."
        lines = [header, ""]
        for _, course in picks:
            requirements = course.get("requirements_text") or "No prerequisites listed."
            lines.append(f"- **{course['course_id']} {course['title']}** ({course.get('units_text', '?')} units). {requirements}")
            if completed is not None:
                verdict = eligibility_from_requirements(course["course_id"], completed, set(), self.requirements)
                if verdict is not None and not verdict[0]:
                    lines.append(f"  - Not yet eligible: {verdict[1]}.")
                elif verdict is not None and "could not be verified" in verdict[1]:
                    lines.append("  - Prerequisites could not be fully verified automatically; confirm with an advisor.")
                elif verdict is not None:
                    lines.append("  - You meet the checkable prerequisites for this course.")
        lines.append("")
        lines.append("Confirm your final elective choices with your faculty advisor; some courses have conditions the transcript cannot verify.")
        return "\n".join(lines)


_default: ElectiveAdvisor | None = None


def recommend_electives(query: str, completed: set[str] | None = None) -> str | None:
    global _default
    if _default is None:
        _default = ElectiveAdvisor()
    return _default.recommend(query, completed)
