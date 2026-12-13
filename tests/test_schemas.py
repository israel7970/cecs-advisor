import pytest
from pydantic import ValidationError

from src.schemas import (
    BenchmarkItem,
    Course,
    Section,
    StudentProfile,
    TranscriptEntry,
    compute_gpa,
    hhmm_to_minutes,
)


def make_section(**overrides):
    data = dict(
        section_id="12345",
        course_id="COMP 110",
        term="Fall 2027",
        days=["Mon", "Wed"],
        start_minute=hhmm_to_minutes("09:30"),
        end_minute=hhmm_to_minutes("10:45"),
        delivery_format="in_person",
        building="Jacaranda Hall",
        room="1234",
        instructor="Test Instructor",
        instructor_rating=4.2,
        seats_total=30,
        seats_available=10,
    )
    data.update(overrides)
    return Section(**data)


def test_valid_course_with_lab_suffix():
    course = Course(course_id="COMP 122/L", title="Architecture", units=4)
    assert course.is_upper_division is False


def test_upper_division_detection():
    course = Course(course_id="COMP 380", title="Software Engineering", units=3)
    assert course.is_upper_division is True


def test_bad_course_id_rejected():
    with pytest.raises(ValidationError):
        Course(course_id="comp110", title="Intro", units=3)


def test_bad_prereq_id_rejected():
    with pytest.raises(ValidationError):
        Course(course_id="COMP 182", title="Data Structures", units=3, prerequisites=[["bogus"]])


def test_section_end_before_start_rejected():
    with pytest.raises(ValidationError):
        make_section(start_minute=600, end_minute=540)


def test_section_seats_overflow_rejected():
    with pytest.raises(ValidationError):
        make_section(seats_available=99)


def test_in_person_requires_location():
    with pytest.raises(ValidationError):
        make_section(building=None, room=None)


def test_async_online_section_valid():
    section = make_section(
        delivery_format="online", asynchronous=True,
        days=[], start_minute=None, end_minute=None, building=None, room=None,
    )
    assert section.asynchronous is True


def test_gpa_computation_and_validation():
    transcript = [
        TranscriptEntry(course_id="COMP 110", term="Fall 2025", grade="A", units=4),
        TranscriptEntry(course_id="COMP 122", term="Spring 2026", grade="B", units=4),
    ]
    assert compute_gpa(transcript) == 3.5
    StudentProfile(
        student_id="S00001", standing="sophomore", transcript=transcript,
        cumulative_gpa=3.5, max_units_per_term=15,
    )
    with pytest.raises(ValidationError):
        StudentProfile(
            student_id="S00002", standing="sophomore", transcript=transcript,
            cumulative_gpa=2.0, max_units_per_term=15,
        )


def test_adversarial_item_requires_type():
    with pytest.raises(ValidationError):
        BenchmarkItem(
            question_id="Q001", category="adversarial",
            question="Does COMP 999 exist?", golden_answer="No.",
        )
