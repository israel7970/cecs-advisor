"""Schema for real class-search sections imported from CSUN's class search.

Lecture and lab parts are separate sections here, exactly as the class search
lists them (for example COMP 110 and COMP 110L). Pairing them is the solver's
job, because a student must enroll in both.
"""

import re
from typing import Literal

from pydantic import Field, model_validator

from src.schemas import StrictModel

DayName = Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TERM_PATTERN = r"^(Fall|Spring|Summer|Winter) \d{4}$"


class Meeting(StrictModel):
    days: list[DayName] = Field(min_length=1)
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=1, le=1440)

    @model_validator(mode="after")
    def _ordered(self) -> "Meeting":
        if self.start_minute >= self.end_minute:
            raise ValueError("a meeting must end after it starts")
        if len(set(self.days)) != len(self.days):
            raise ValueError("duplicate days in a meeting")
        return self


class ClassSection(StrictModel):
    course_id: str = Field(pattern=r"^[A-Z]{2,4} \d{3}[A-Z]{0,2}$")
    subject: str
    title_abbrev: str
    component: str = Field(pattern=r"^[A-Z]{2,4}$")
    units: float = Field(gt=0)
    section_number: str
    class_number: str = Field(pattern=r"^\d{5}$")
    online_type: str = ""
    location: str
    meetings: list[Meeting] = Field(default_factory=list)
    time_arranged: bool = False
    seats_available: int = Field(ge=0)
    status: str
    instructor: str
    instructor_is_staff: bool
    consent: str = ""

    @model_validator(mode="after")
    def _meetings_match_arrangement(self) -> "ClassSection":
        if self.time_arranged and self.meetings:
            raise ValueError("an arranged section cannot have fixed meetings")
        if not self.time_arranged and not self.meetings:
            raise ValueError("a section needs meetings unless its time is arranged")
        return self


class TermData(StrictModel):
    term: str = Field(pattern=TERM_PATTERN)
    source: str
    sections: list[ClassSection]

    @model_validator(mode="after")
    def _unique_class_numbers(self) -> "TermData":
        numbers = [s.class_number for s in self.sections]
        if len(numbers) != len(set(numbers)):
            raise ValueError("duplicate class numbers in a term")
        return self
