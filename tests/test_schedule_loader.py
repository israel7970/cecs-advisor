from pathlib import Path
import pytest

from src.schemas import Section, TermSchedule, hhmm_to_minutes
from src.schedule_loader import (
    check_course_eligibility,
    load_term_schedule,
    sections_overlap,
    synthesize_schedule,
)


def _sec(sid: str, cid: str, days: list[str], start: str, end: str, rating: float = 4.0) -> Section:
    return Section(
        section_id=sid,
        course_id=cid,
        term="Fall 2027",
        days=days,
        start_minute=hhmm_to_minutes(start),
        end_minute=hhmm_to_minutes(end),
        delivery_format="in_person",
        building="Jacaranda Hall",
        room="1100",
        instructor="Dr. Test",
        instructor_rating=rating,
        seats_total=30,
        seats_available=15,
    )


def test_zero_overlap_on_conflicting_sections():
    s1 = _sec("10001", "COMP 310", ["Mon", "Wed"], "10:00", "11:15", rating=4.8)
    s2 = _sec("10002", "COMP 333", ["Mon", "Wed"], "10:30", "11:45", rating=4.6)
    s3 = _sec("10003", "COMP 333", ["Tue", "Thu"], "10:30", "11:45", rating=4.2)

    assert sections_overlap(s1, s2) is True
    assert sections_overlap(s1, s3) is False

    sched = TermSchedule(term="Fall 2027", sections=[s1, s2, s3])
    sol = synthesize_schedule(schedule=sched, target_courses=["COMP 310", "COMP 333"], max_units=12)

    assert sol.has_any_time_overlap() is False
    chosen_ids = {item.section.section_id for item in sol.selected}
    assert chosen_ids == {"10001", "10003"}


def test_prerequisite_interlock_blocks_ineligible_course():
    cat = {
        "COMP 380/L": {
            "course_id": "COMP 380/L",
            "units_text": "2/1",
            "prerequisites": [["COMP 282"]],
            "min_prereq_grade": "C-",
        }
    }
    ok_missing, _ = check_course_eligibility("COMP 380/L", set(), {"COMP 380/L"}, cat["COMP 380/L"])
    assert ok_missing is False

    ok_met, _ = check_course_eligibility("COMP 380/L", {"COMP 282"}, {"COMP 380/L"}, cat["COMP 380/L"])
    assert ok_met is True


def test_real_term_schedule_when_present():
    path = Path("data/schedules/term_2027_fall.json")
    if not path.exists():
        pytest.skip("term_2027_fall.json not present.")
    sched = load_term_schedule(path)
    assert len(sched.sections) > 0
