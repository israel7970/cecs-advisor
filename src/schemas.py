"""Data schemas for the CECS Advisor platform.

Every dataset (catalog, students, schedules, benchmark) is validated against
these models. Invalid data raises an error at creation time instead of
silently corrupting later modules (RAG engine, constraint solver).
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

COURSE_ID_REGEX = r"^[A-Z]{2,4} \d{3}[A-Z]?(/L)?$"
TERM_REGEX = r"^(Winter|Spring|Summer|Fall) \d{4}$"
STUDENT_ID_REGEX = r"^S\d{5}$"
SECTION_ID_REGEX = r"^\d{5}$"

Grade = Literal[
    "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F",
    "W", "WU", "CR", "NC", "I",
]
Day = Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
DeliveryFormat = Literal["in_person", "online", "hybrid"]
FormatPreference = Literal["in_person", "online", "hybrid", "no_preference"]
TimePreference = Literal["morning", "afternoon", "evening", "no_preference"]
Specialization = Literal[
    "AI/ML", "Systems", "Security", "Software Engineering",
    "Theory", "Graphics/Games", "Data/Databases", "Networks",
]
Standing = Literal["freshman", "sophomore", "junior", "senior"]

GRADE_POINTS = {
    "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7,
    "C+": 2.3, "C": 2.0, "C-": 1.7, "D+": 1.3, "D": 1.0, "D-": 0.7, "F": 0.0,
}


def minutes_to_hhmm(minutes: int) -> str:
    """Convert minutes-after-midnight to a 24h 'HH:MM' string."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def hhmm_to_minutes(hhmm: str) -> int:
    """Convert a 24h 'HH:MM' string to minutes-after-midnight."""
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def _check_course_id(course_id: str) -> str:
    if not re.match(COURSE_ID_REGEX, course_id):
        raise ValueError(f"Invalid course id: {course_id!r}")
    return course_id


class StrictModel(BaseModel):
    """Base class: unknown fields are rejected and strings are stripped."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Course(StrictModel):
    """One catalog course. Prerequisites are stored as AND-of-ORs.

    Example: [["COMP 122", "ECE 240"], ["COMP 182"]] means
    (COMP 122 OR ECE 240) AND COMP 182.
    """

    course_id: str
    title: str = Field(min_length=3)
    units: float = Field(ge=0, le=6)
    description: str = ""
    prerequisites: list[list[str]] = Field(default_factory=list)
    corequisites: list[str] = Field(default_factory=list)
    min_prereq_grade: Grade = "C-"
    specializations: list[Specialization] = Field(default_factory=list)
    typically_offered: list[Literal["Fall", "Spring", "Summer", "Winter"]] = Field(
        default_factory=list
    )

    @field_validator("course_id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        return _check_course_id(v)

    @field_validator("prerequisites")
    @classmethod
    def _valid_prereqs(cls, v: list[list[str]]) -> list[list[str]]:
        for group in v:
            if not group:
                raise ValueError("Empty OR-group in prerequisites")
            for cid in group:
                _check_course_id(cid)
        return v

    @field_validator("corequisites")
    @classmethod
    def _valid_coreqs(cls, v: list[str]) -> list[str]:
        for cid in v:
            _check_course_id(cid)
        return v

    @property
    def is_upper_division(self) -> bool:
        number = int(re.search(r"\d{3}", self.course_id).group())
        return number >= 300


class TranscriptEntry(StrictModel):
    """One completed (or attempted) course on a student's transcript."""

    course_id: str
    term: str = Field(pattern=TERM_REGEX)
    grade: Grade
    units: float = Field(ge=0, le=6)

    @field_validator("course_id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        return _check_course_id(v)


def compute_gpa(entries: list[TranscriptEntry]) -> float | None:
    """Unit-weighted GPA over letter-graded entries; None if none exist."""
    total_points = 0.0
    total_units = 0.0
    for entry in entries:
        if entry.grade in GRADE_POINTS:
            total_points += GRADE_POINTS[entry.grade] * entry.units
            total_units += entry.units
    if total_units == 0:
        return None
    return round(total_points / total_units, 2)


class StudentProfile(StrictModel):
    """A synthetic student. allows_profile_sharing drives the FERPA opt-out."""

    student_id: str = Field(pattern=STUDENT_ID_REGEX)
    major: str = "Computer Science"
    standing: Standing
    transcript: list[TranscriptEntry] = Field(default_factory=list)
    cumulative_gpa: float | None = Field(default=None, ge=0.0, le=4.0)
    time_preference: TimePreference = "no_preference"
    format_preference: FormatPreference = "no_preference"
    preferred_specializations: list[Specialization] = Field(default_factory=list)
    max_units_per_term: int = Field(ge=3, le=18)
    works_part_time: bool = False
    allows_profile_sharing: bool = True

    @model_validator(mode="after")
    def _gpa_matches_transcript(self) -> "StudentProfile":
        computed = compute_gpa(self.transcript)
        if computed is None:
            if self.cumulative_gpa is not None:
                raise ValueError("GPA set but transcript has no graded courses")
        else:
            if self.cumulative_gpa is None or abs(self.cumulative_gpa - computed) > 0.01:
                raise ValueError(
                    f"GPA {self.cumulative_gpa} does not match transcript ({computed})"
                )
        return self

    def completed_course_ids(self, min_grade: Grade = "D-") -> set[str]:
        """Course ids passed with at least min_grade (used by prereq checks)."""
        threshold = GRADE_POINTS[min_grade]
        return {
            e.course_id
            for e in self.transcript
            if e.grade in GRADE_POINTS and GRADE_POINTS[e.grade] >= threshold
        }


class GlobalCourseTrend(StrictModel):
    """Institution-wide statistics. Safe to use when a student opts out."""

    course_id: str
    avg_fill_rate: float = Field(ge=0.0, le=1.0)
    bottleneck_score: float = Field(ge=0.0, le=1.0)
    avg_grade_points: float = Field(ge=0.0, le=4.0)
    avg_waitlist_size: int = Field(ge=0)
    popularity_rank: int = Field(ge=1)
    note: str = ""

    @field_validator("course_id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        return _check_course_id(v)


class StudentDataset(StrictModel):
    """Top-level structure of students.json."""

    seed: int
    students: list[StudentProfile]
    global_trends: list[GlobalCourseTrend]

    @model_validator(mode="after")
    def _unique_ids(self) -> "StudentDataset":
        ids = [s.student_id for s in self.students]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate student_id values")
        return self


class Section(StrictModel):
    """One offered section of a course in a specific term.

    Times are integers (minutes after midnight) so overlap checks in the
    solver are plain arithmetic: a.start < b.end and b.start < a.end.
    """

    section_id: str = Field(pattern=SECTION_ID_REGEX)
    course_id: str
    term: str = Field(pattern=TERM_REGEX)
    days: list[Day] = Field(default_factory=list)
    start_minute: int | None = Field(default=None, ge=0, le=1439)
    end_minute: int | None = Field(default=None, ge=0, le=1439)
    delivery_format: DeliveryFormat
    asynchronous: bool = False
    building: str | None = None
    room: str | None = None
    instructor: str = Field(min_length=2)
    instructor_rating: float = Field(ge=1.0, le=5.0)
    instructor_specializations: list[Specialization] = Field(default_factory=list)
    seats_total: int = Field(ge=1)
    seats_available: int = Field(ge=0)

    @field_validator("course_id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        return _check_course_id(v)

    @field_validator("days")
    @classmethod
    def _unique_days(cls, v: list[str]) -> list[str]:
        if len(v) != len(set(v)):
            raise ValueError("Duplicate meeting days")
        return v

    @model_validator(mode="after")
    def _check_consistency(self) -> "Section":
        if self.seats_available > self.seats_total:
            raise ValueError("seats_available exceeds seats_total")

        if self.asynchronous:
            if self.delivery_format != "online":
                raise ValueError("Only online sections can be asynchronous")
            if self.days or self.start_minute is not None or self.end_minute is not None:
                raise ValueError("Asynchronous sections must have no meeting times")
        else:
            if not self.days or self.start_minute is None or self.end_minute is None:
                raise ValueError("Synchronous sections need days, start and end")
            if self.end_minute <= self.start_minute:
                raise ValueError("end_minute must be after start_minute")

        if self.delivery_format in ("in_person", "hybrid"):
            if not self.building or not self.room:
                raise ValueError("In-person/hybrid sections need building and room")
        return self


class TermSchedule(StrictModel):
    """Top-level structure of schedules/term_YYYY_SEASON.json."""

    term: str = Field(pattern=TERM_REGEX)
    sections: list[Section]

    @model_validator(mode="after")
    def _check_sections(self) -> "TermSchedule":
        ids = [s.section_id for s in self.sections]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate section_id values")
        for s in self.sections:
            if s.term != self.term:
                raise ValueError(f"Section {s.section_id} term mismatch")
        return self


class BenchmarkItem(StrictModel):
    """One golden Q&A pair. verified stays False until checked by a human."""

    question_id: str = Field(pattern=r"^Q\d{3}$")
    category: Literal["standard", "adversarial"]
    adversarial_type: (
        Literal["nonexistent_course", "false_premise", "ambiguous", "out_of_scope"] | None
    ) = None
    question: str = Field(min_length=10)
    golden_answer: str = Field(min_length=1)
    source_reference: str = ""
    requires_personal_data: bool = False
    verified: bool = False

    @model_validator(mode="after")
    def _adversarial_needs_type(self) -> "BenchmarkItem":
        if self.category == "adversarial" and self.adversarial_type is None:
            raise ValueError("Adversarial items need an adversarial_type")
        return self


class BenchmarkSuite(StrictModel):
    """Top-level structure of benchmark_eval.json."""

    items: list[BenchmarkItem]

    @model_validator(mode="after")
    def _unique_ids(self) -> "BenchmarkSuite":
        ids = [i.question_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate question_id values")
        return self
