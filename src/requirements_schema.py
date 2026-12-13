"""Schema for structured prerequisite and corequisite rules.

Each catalog requirement sentence is split into clauses. A clause is either
understood completely (kind 'courses' or 'non_course') or kept verbatim and
marked 'unparsed' so nothing downstream can mistake a guess for a rule.
"""

from typing import Literal

from pydantic import Field, model_validator

from src.schemas import StrictModel

ClauseKind = Literal["courses", "non_course", "unparsed"]
NonCourseType = Literal[
    "writing_requirement", "ge_requirement", "consent", "standing", "admission", "placement"
]
MinGrade = Literal["A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-"]
ParseStatus = Literal["parsed", "assumed", "unparsed"]


class RequirementClause(StrictModel):
    """One semicolon-separated piece of a requirement sentence.

    alternatives is an OR of AND-groups: [["A", "B"], ["C"]] means (A and B) or C.
    """

    text: str = Field(min_length=1)
    kind: ClauseKind
    alternatives: list[list[str]] = Field(default_factory=list)
    min_grade: MinGrade | None = None
    allows_equivalent: bool = False
    non_course_type: NonCourseType | None = None

    @model_validator(mode="after")
    def _shape_matches_kind(self) -> "RequirementClause":
        if self.kind == "courses":
            if not self.alternatives or any(not group for group in self.alternatives):
                raise ValueError("a 'courses' clause needs non-empty alternatives")
            if self.non_course_type is not None:
                raise ValueError("a 'courses' clause cannot have a non_course_type")
        elif self.kind == "non_course":
            if self.non_course_type is None:
                raise ValueError("a 'non_course' clause needs a non_course_type")
            if self.alternatives or self.min_grade is not None or self.allows_equivalent:
                raise ValueError("a 'non_course' clause cannot carry course data")
        else:
            if self.alternatives or self.min_grade is not None or self.non_course_type is not None:
                raise ValueError("an 'unparsed' clause must stay verbatim, with no structured data")
        return self


class CourseRequirements(StrictModel):
    """All parsed rules for one course, plus the verbatim leftovers."""

    course_id: str
    requirements_text: str
    prerequisites: list[RequirementClause] = Field(default_factory=list)
    corequisites: list[RequirementClause] = Field(default_factory=list)
    pre_or_corequisites: list[RequirementClause] = Field(default_factory=list)
    recommended_text: str = ""
    conditional_text: str = ""
    other_text: str = ""
    status: ParseStatus
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _status_matches_reasons(self) -> "CourseRequirements":
        if self.status == "parsed" and self.review_reasons:
            raise ValueError("a 'parsed' course must have no review reasons")
        if self.status != "parsed" and not self.review_reasons:
            raise ValueError("an 'assumed' or 'unparsed' course needs at least one review reason")
        return self


class RequirementsData(StrictModel):
    """Top-level structure of catalog_requirements.json."""

    catalog_year: str
    items: list[CourseRequirements]

    @model_validator(mode="after")
    def _unique_ids(self) -> "RequirementsData":
        ids = [item.course_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate course_id values")
        return self
