from pathlib import Path

import pytest

from src.real_solver import Preferences, available_terms, describe, load_term, solve, verify_no_overlap

REAL = Path("data/real_schedules")


def sec(course_id, number, class_number, days, start, end, component="LEC", status="Open", seats=10):
    meetings = [{"days": days, "start_minute": start, "end_minute": end}] if days else []
    return {"course_id": course_id, "subject": "COMP", "title_abbrev": "X", "component": component, "units": 3 if component == "LEC" else 1,
            "section_number": number, "class_number": class_number, "online_type": "", "location": "JD1",
            "meetings": meetings, "time_arranged": not days, "seats_available": seats, "status": status,
            "instructor": "Staff", "instructor_is_staff": True, "consent": ""}


def make(sections):
    from src.real_schedule_schema import TermData
    return TermData.model_validate({"term": "Fall 2030", "source": "t", "sections": sections})


def test_lecture_and_lab_are_bundled_by_section_number():
    data = make([sec("COMP 110", "01", "10001", ["Mon"], 540, 600), sec("COMP 110L", "01", "10002", ["Wed"], 540, 600, "LAB"),
                 sec("COMP 110L", "02", "10003", ["Fri"], 540, 600, "LAB")])
    result = solve(data, ["COMP 110/L"])
    assert [s.class_number for s in result.bundles[0].sections] == ["10001", "10002"]


def test_overlap_forces_other_section():
    data = make([sec("COMP 110", "01", "10001", ["Mon"], 540, 600), sec("COMP 110", "02", "10002", ["Mon"], 700, 760),
                 sec("COMP 182", "01", "10003", ["Mon"], 560, 620)])
    result = solve(data, ["COMP 110", "COMP 182"])
    assert len(result.bundles) == 2 and verify_no_overlap(result.bundles)


def test_impossible_course_is_reported_not_overlapped():
    data = make([sec("COMP 110", "01", "10001", ["Mon"], 540, 600), sec("COMP 182", "01", "10003", ["Mon"], 560, 620)])
    result = solve(data, ["COMP 110", "COMP 182"])
    assert len(result.bundles) == 1 and len(result.unscheduled) == 1


def test_closed_sections_skipped_and_unoffered_reported():
    data = make([sec("COMP 110", "01", "10001", ["Mon"], 540, 600, status="Closed", seats=0)])
    result = solve(data, ["COMP 110", "COMP 999"])
    assert not result.bundles and "closed" in result.unscheduled["COMP 110"] and "not offered" in result.unscheduled["COMP 999"]
    assert solve(data, ["COMP 110"], Preferences(include_closed=True)).bundles


def test_async_section_never_conflicts():
    data = make([sec("COMP 110", "01", "10001", None, 0, 0), sec("COMP 182", "01", "10003", ["Mon"], 560, 620)])
    assert len(solve(data, ["COMP 110", "COMP 182"]).bundles) == 2


def test_avoid_day_preference():
    data = make([sec("COMP 110", "01", "10001", ["Fri"], 540, 600), sec("COMP 110", "02", "10002", ["Tue"], 540, 600)])
    assert solve(data, ["COMP 110"], Preferences(avoid_days=("Fri",))).bundles[0].sections[0].class_number == "10002"


@pytest.mark.skipif(not (REAL / "term_2026_fall.json").exists(), reason="real term not imported")
def test_real_fall_2026_has_no_overlap():
    assert "Fall 2026" in available_terms()
    data = load_term("Fall 2026")
    result = solve(data, ["COMP 182", "COMP 282", "COMP 110", "COMP 322", "COMP 333"], Preferences(avoid_days=("Fri", "Sat")))
    assert verify_no_overlap(result.bundles) and result.bundles
    print(describe(result))
