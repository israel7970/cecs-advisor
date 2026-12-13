"""Schema for the real, parsed CSUN catalog.

Kept separate from the Phase 1 placeholder schema (src/schemas.py) so the
existing generators and tests keep working until we migrate them.
"""

from typing import Literal

import re

from pydantic import Field, field_validator, model_validator

from src.schemas import StrictModel

CATALOG_COURSE_ID_REGEX = r"^[A-Z]{2,4} \d{3}[A-Z0-9,/\-]*$"

UnitsKind = Literal["fixed", "lecture_lab", "range", "choice", "other"]
LevelBand = Literal["lower_division", "upper_division", "level_500", "level_600"]


class CatalogCourse(StrictModel):
    """One course exactly as the catalog lists it (e.g. 'COMP 380/L')."""

    course_id: str = Field(pattern=CATALOG_COURSE_ID_REGEX)
    subject: str
    number: int = Field(ge=100, le=999)
    title: str = Field(min_length=3)
    units_text: str
    units_kind: UnitsKind
    lecture_units: float | None = None
    lab_units: float | None = None
    units_min: float | None = None
    units_max: float | None = None
    level_band: LevelBand
    requirements_text: str = ""
    referenced_courses: list[str] = Field(default_factory=list)
    description: str = ""
    url: str
    catalog_year: str

    @field_validator("referenced_courses")
    @classmethod
    def _valid_references(cls, v: list[str]) -> list[str]:
        for course_id in v:
            if not re.match(CATALOG_COURSE_ID_REGEX, course_id):
                raise ValueError(f"Invalid referenced course id: {course_id!r}")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> "CatalogCourse":
        subject, number_text = self.course_id.split(" ", 1)
        if subject != self.subject or int(number_text[:3]) != self.number:
            raise ValueError("subject/number do not match course_id")

        if self.units_kind == "other":
            if self.units_min is not None or self.units_max is not None:
                raise ValueError("unrecognized units must not carry numeric values")
        else:
            if self.units_min is None or self.units_max is None:
                raise ValueError("units_min and units_max are required")
            if self.units_min > self.units_max:
                raise ValueError("units_min exceeds units_max")

        if self.units_kind == "lecture_lab":
            if self.lecture_units is None or self.lab_units is None:
                raise ValueError("lecture_lab units need lecture_units and lab_units")
        elif self.lecture_units is not None or self.lab_units is not None:
            raise ValueError("only lecture_lab units may set lecture_units/lab_units")
        return self


class CatalogData(StrictModel):
    """Top-level structure of catalog_courses.json."""

    catalog_year: str = Field(pattern=r"^\d{4}-\d{4}$")
    source_url: str
    courses: list[CatalogCourse]

    @model_validator(mode="after")
    def _unique_ids(self) -> "CatalogData":
        ids = [c.course_id for c in self.courses]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate course_id values")
        return self
