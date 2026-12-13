import json

import pytest

from src import interlock
from src.electives import ElectiveAdvisor, detect_track


def course(course_id, title, description="", units="3", requirements=""):
    subject, rest = course_id.split(" ", 1)
    return {"course_id": course_id, "subject": subject, "number": int(rest[:3]), "title": title,
            "description": description, "units_text": units, "requirements_text": requirements}


@pytest.fixture
def advisor(tmp_path):
    (tmp_path / "c.json").write_text(json.dumps({"courses": [
        course("COMP 442", "Machine Learning Principles", "Neural networks.", requirements="Prerequisites: COMP 380/L and MATH 340."),
        course("COMP 643", "Deep Learning", "Neural models.", requirements="Prerequisites: COMP 442."),
        course("COMP 482", "Algorithm Design and Analysis", "Machine learning of algorithms."),
        course("COMP 150", "Intro to Machine Learning", "Lower division."),
        course("COMP 424", "Computer Security", "Cryptography."),
        course("MATH 481A", "Numerical Analysis", "Machine learning math."),
    ]}), encoding="utf-8")
    (tmp_path / "r.json").write_text(json.dumps({"items": [
        {"course_id": "COMP 442", "status": "parsed",
         "prerequisites": [{"kind": "courses", "alternatives": [["COMP 380/L"]], "min_grade": None},
                           {"kind": "courses", "alternatives": [["MATH 340"]], "min_grade": None}]},
    ]}), encoding="utf-8")
    return ElectiveAdvisor(tmp_path / "c.json", tmp_path / "r.json")


def test_detects_the_track_only_for_elective_questions():
    assert detect_track("I finished my required courses; which AI electives should I take?") == "AI / machine learning"
    assert detect_track("What is machine learning?") is None
    assert detect_track("Which electives are good for security?") == "security / networking"


def test_only_eligible_elective_levels_are_listed(advisor):
    text = advisor.recommend("Which machine learning electives can I take?")
    assert "**COMP 442" in text
    assert "**COMP 643" not in text
    assert "**COMP 482" not in text
    assert "**COMP 150" not in text
    assert "**MATH 481A" not in text


def test_completed_courses_are_removed_and_eligibility_is_reported(advisor, monkeypatch):
    monkeypatch.setattr(interlock, "VERIFIABLE_SUBJECTS", None)
    text = advisor.recommend("AI electives please", completed={"COMP 380", "MATH 340"})
    assert "You meet the checkable prerequisites" in text
    text = advisor.recommend("AI electives please", completed={"COMP 380"})
    assert "Not yet eligible" in text
    text = advisor.recommend("AI electives please", completed={"COMP 442"})
    assert "**COMP 442" not in text


def test_non_elective_questions_pass_through(advisor):
    assert advisor.recommend("What are the prerequisites for COMP 442?") is None


def test_missing_data_disables_the_recommender(tmp_path):
    empty = ElectiveAdvisor(tmp_path / "x.json", tmp_path / "y.json")
    assert empty.recommend("AI electives") is None
