"""Unified Intent Router orchestrating Module A (Advisory RAG) and Module B (Schedule Solver)."""

from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from src.advisory_engine import (
    AdvisoryRAGEngine,
    AdvisoryResult,
    DEFAULT_OLLAMA_MODEL,
    find_student_profile,
)
from src.schedule_loader import (
    ScheduleSolution,
    load_catalog_courses_map,
    load_term_schedule,
    synthesize_schedule,
)
from src.electives import recommend_electives
from src.guardrails import check_guardrails
from src.schemas import StudentProfile, minutes_to_hhmm

LOGGER = logging.getLogger(__name__)

IntentType = Literal["advisory", "schedule", "hybrid"]

COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,4}\s+\d{3}[A-Z]?(?:/L)?)\b")
SCHEDULE_KEYWORDS = {
    "schedule",
    "timetable",
    "conflict",
    "conflicts",
    "overlap",
    "overlaps",
    "section",
    "sections",
    "enroll",
    "registration",
    "timeslot",
    "time slot",
    "fall 2027",
    "spring 2029",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "morning",
    "evening",
}
ADVISORY_KEYWORDS = {
    "prerequisite",
    "prerequisites",
    "corequisite",
    "corequisites",
    "policy",
    "grade",
    "gpa",
    "unit",
    "units",
    "elective",
    "electives",
    "specialization",
    "recommend",
    "bottleneck",
    "ferpa",
    "privacy",
    "degree",
    "requirement",
    "requirements",
}


@dataclass
class UnifiedResponse:
    """Combined output from the Unified Intent Router."""

    intent: IntentType
    privacy_mode: str
    used_personal_data: bool
    advisory: AdvisoryResult | None = None
    schedule_solution: ScheduleSolution | None = None
    summary_text: str = ""
    warnings: list[str] = field(default_factory=list)


def classify_intent(query: str) -> IntentType:
    """Classify a user query as 'advisory', 'schedule', or 'hybrid'."""
    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")
    lower = query.lower()

    has_schedule = any(kw in lower for kw in SCHEDULE_KEYWORDS)
    has_advisory = any(kw in lower for kw in ADVISORY_KEYWORDS)

    if has_schedule and has_advisory:
        return "hybrid"
    if has_schedule:
        return "schedule"
    return "advisory"


def extract_mentioned_courses(query: str, catalog_courses_by_id: dict[str, dict]) -> list[str]:
    """Extract course codes from query, falling back to core starter courses if none named."""
    found: list[str] = []
    seen: set[str] = set()
    for match in COURSE_CODE_RE.findall(query.upper()):
        norm = " ".join(match.split())
        if norm not in seen:
            seen.add(norm)
            found.append(norm)
    if found:
        return found

    default_candidates = ["COMP 110", "COMP 182", "COMP 256", "COMP 282", "COMP 380"]
    return [c for c in default_candidates if c in catalog_courses_by_id] or default_candidates[:3]


class UnifiedAdvisorRouter:
    """Orchestrates Module A and Module B with explicit FERPA privacy enforcement."""

    def __init__(
        self,
        advisory_engine: AdvisoryRAGEngine | None = None,
        catalog_path: Path = Path("data/csun_catalog.json"),
        schedule_dir: Path = Path("data/schedules"),
        ollama_model: str = DEFAULT_OLLAMA_MODEL,
    ) -> None:
        self.advisory_engine = advisory_engine or AdvisoryRAGEngine(ollama_model=ollama_model)
        self.catalog_path = catalog_path
        self.schedule_dir = schedule_dir
        self.catalog_map = load_catalog_courses_map(catalog_path)

    def resolve_schedule_path(self, term: str | None) -> Path:
        """Map a term string or filename to a schedule JSON path in data/schedules."""
        if term:
            candidate = Path(term)
            if candidate.exists():
                return candidate
            norm = term.strip().lower().replace(" ", "_")
            if not norm.startswith("term_"):
                parts = norm.split("_")
                if len(parts) == 2:
                    # e.g. "fall_2027" -> "term_2027_fall.json"
                    norm = f"term_{parts[1]}_{parts[0]}"
                else:
                    norm = f"term_{norm}"
            if not norm.endswith(".json"):
                norm = f"{norm}.json"
            specific = self.schedule_dir / norm
            if specific.exists():
                return specific

        available = sorted(self.schedule_dir.glob("term_*.json"))
        if not available:
            raise FileNotFoundError(f"No term schedule JSON files found in {self.schedule_dir}")
        return available[0]

    def _effective_student(
        self, student_id: str | None, force_privacy_opt_out: bool
    ) -> tuple[StudentProfile | None, str, bool]:
        """Apply UI/caller privacy opt-out on top of profile's allows_profile_sharing flag."""
        profile = find_student_profile(self.advisory_engine.student_dataset, student_id)
        if profile is None:
            return None, "public_global_only", False

        if force_privacy_opt_out or not profile.allows_profile_sharing:
            sanitized = profile.model_copy(update={"allows_profile_sharing": False})
            return sanitized, "ferpa_opt_out_fallback", False

        return profile, "personalized_opt_in", True

    def route(
        self,
        query: str,
        student_id: str | None = None,
        term: str | None = "Fall 2027",
        target_courses: list[str] | None = None,
        max_units: float | None = None,
        force_privacy_opt_out: bool = False,
        use_llm: bool = True,
    ) -> UnifiedResponse:
        """Route query across Module A, Module B, or both."""
        intent = classify_intent(query)
        guard = check_guardrails(query)
        if guard is not None:
            return UnifiedResponse(
                intent="advisory",
                privacy_mode="public_global_only",
                used_personal_data=False,
                summary_text=guard.message,
                warnings=[f"guardrail:{guard.kind}"],
            )
        effective_student, privacy_mode, used_personal = self._effective_student(
            student_id=student_id, force_privacy_opt_out=force_privacy_opt_out
        )
        warnings: list[str] = []

        elective_text = recommend_electives(
            query,
            effective_student.completed_course_ids(min_grade="C-")
            if effective_student is not None and effective_student.allows_profile_sharing
            else None,
        )
        if elective_text is not None:
            return UnifiedResponse(
                intent="advisory",
                privacy_mode=privacy_mode,
                used_personal_data=used_personal,
                summary_text=elective_text,
            )
        advisory_res: AdvisoryResult | None = None
        schedule_sol: ScheduleSolution | None = None

        if intent in ("advisory", "hybrid"):
            if force_privacy_opt_out and student_id:
                orig_id = self.advisory_engine.student_dataset.students[0].student_id
                # Temporarily pass None to AdvisoryRAGEngine so no personal profile is loaded
                advisory_res = self.advisory_engine.advise(
                    query=query, student_id=None, use_llm=use_llm
                )
                advisory_res.privacy_mode = "ferpa_opt_out_fallback"
                advisory_res.used_personal_data = False
            else:
                advisory_res = self.advisory_engine.advise(
                    query=query, student_id=student_id, use_llm=use_llm
                )

        if intent in ("schedule", "hybrid"):
            sched_path = self.resolve_schedule_path(term)
            term_sched = load_term_schedule(sched_path)
            courses_to_try = target_courses or extract_mentioned_courses(query, self.catalog_map)
            schedule_sol = synthesize_schedule(
                schedule=term_sched,
                target_courses=courses_to_try,
                catalog_courses_by_id=self.catalog_map,
                student=effective_student,
                max_units=max_units,
            )
            if schedule_sol.blocked_courses:
                for blocked_cid, reason in schedule_sol.blocked_courses.items():
                    warnings.append(f"{blocked_cid} not scheduled: {reason}")

        summary_parts: list[str] = []
        if advisory_res is not None:
            summary_parts.append(advisory_res.answer)
        if schedule_sol is not None:
            lines = [
                f"Synthesized {schedule_sol.term} Schedule ({schedule_sol.total_units} units, "
                f"score={schedule_sol.score}, 0% time overlap):"
            ]
            for item in schedule_sol.selected:
                sec = item.section
                if sec.asynchronous:
                    slot = "Async Online"
                else:
                    days = ",".join(sec.days)
                    slot = (
                        f"{days} {minutes_to_hhmm(sec.start_minute)}-{minutes_to_hhmm(sec.end_minute)}"
                    )
                lines.append(
                    f"- {sec.course_id} (Sec {sec.section_id}, {item.units}u): {slot} "
                    f"[{sec.delivery_format}] | {sec.instructor} ({sec.instructor_rating})"
                )
            if schedule_sol.blocked_courses:
                lines.append(f"Blocked courses: {schedule_sol.blocked_courses}")
            summary_parts.append("\n".join(lines))

        return UnifiedResponse(
            intent=intent,
            privacy_mode=privacy_mode,
            used_personal_data=used_personal,
            advisory=advisory_res,
            schedule_solution=schedule_sol,
            summary_text="\n\n".join(summary_parts).strip(),
            warnings=warnings,
        )


def main() -> None:
    """CLI test entrypoint for UnifiedAdvisorRouter."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description="Test UnifiedAdvisorRouter.")
    parser.add_argument("--query", type=str, required=True, help="User prompt.")
    parser.add_argument("--student-id", type=str, default=None, help="Student ID (e.g., S00001).")
    parser.add_argument("--term", type=str, default="Fall 2027", help="Target term.")
    parser.add_argument("--opt-out", action="store_true", help="Force FERPA privacy opt-out.")
    parser.add_argument("--no-llm", action="store_true", help="Skip Ollama LLM call.")
    args = parser.parse_args()

    try:
        router = UnifiedAdvisorRouter()
        resp = router.route(
            query=args.query,
            student_id=args.student_id,
            term=args.term,
            force_privacy_opt_out=args.opt_out,
            use_llm=not args.no_llm,
        )
        print(
            f"Intent: {resp.intent} | Privacy: {resp.privacy_mode} | "
            f"Personal Data Used: {resp.used_personal_data}"
        )
        print("-" * 60)
        print(resp.summary_text)
    except (OSError, FileNotFoundError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        LOGGER.error("Router failed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
