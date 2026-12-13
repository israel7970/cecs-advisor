import pytest

from src import interlock
from src.interlock import eligibility_from_requirements, resolve_course_id


def clause(*groups, kind="courses", min_grade=None):
    return {"kind": kind, "alternatives": [list(g) for g in groups], "min_grade": min_grade}


REQS = {
    "COMP 282": {"status": "parsed", "prerequisites": [clause(["COMP 182/L"], min_grade="C-"), clause(["MATH 150A"])]},
    "COMP 322": {"status": "assumed", "prerequisites": [clause(["COMP 222"], ["CIT 210/L"], ["ECE 422", "ECE 425/L"])],
                 "corequisites": [clause(["COMP 322L"])]},
    "COMP 380": {"status": "parsed", "prerequisites": [clause(["COMP 282"], ["CIT 270/L"]), {"kind": "non_course", "alternatives": []}],
                 "pre_or_corequisites": [clause(["MATH 444"])]},
    "COMP 442": {"status": "unparsed", "prerequisites": []},
}


def check(course, completed, planned=()):
    return eligibility_from_requirements(course, set(completed), set(planned), REQS)


def test_every_clause_must_hold():
    assert check("COMP 282", ["COMP 182", "MATH 150A"]) == (True, "Eligible")
    ok, reason = check("COMP 282", ["COMP 182"])
    assert not ok and "MATH 150A" in reason
    ok, reason = check("COMP 282", ["MATH 150A"])
    assert not ok and "grade C- or better" in reason


def test_alternatives_are_ored_and_groups_are_anded():
    assert check("COMP 322", ["CIT 210"])[0]
    assert check("COMP 322", ["ECE 422", "ECE 425"])[0]
    assert not check("COMP 322", ["ECE 422"])[0]


def test_lab_half_corequisite_is_the_course_itself():
    assert check("COMP 322", ["COMP 222"]) == (True, "Eligible")


def test_pre_or_corequisite_can_be_planned_in_the_same_term():
    assert not check("COMP 380", ["COMP 282"])[0]
    assert check("COMP 380", ["COMP 282"], ["MATH 444"])[0]


def test_non_course_clauses_are_not_enforced():
    assert check("COMP 380", ["CIT 270", "MATH 444"])[0]


def test_unparsed_courses_are_flagged_not_blocked():
    ok, reason = check("COMP 442", [])
    assert ok and "could not be verified" in reason


def test_unknown_course_returns_none():
    assert check("COMP 999", []) is None


def test_resolve_course_id():
    known = {"COMP 110/L", "COMP 111A/L", "COMP 111B/L", "COMP 282"}
    assert resolve_course_id("COMP 110", known) == "COMP 110/L"
    assert resolve_course_id("COMP 282", known) == "COMP 282"
    assert resolve_course_id("COMP 111", known) == "COMP 111"
    assert resolve_course_id("COMP 999", known) == "COMP 999"


def test_ids_are_compared_without_the_lab_suffix():
    assert check("COMP 322/L", ["COMP 222"]) == (True, "Eligible")
    assert check("COMP 282", ["COMP 182", "MATH 150A"]) == (True, "Eligible")
    assert check("COMP 282", ["COMP 182/L", "MATH 150A"]) == (True, "Eligible")


@pytest.fixture(autouse=True)
def verify_every_subject(monkeypatch):
    monkeypatch.setattr(interlock, "VERIFIABLE_SUBJECTS", None)


def test_subjects_missing_from_synthetic_transcripts_are_not_checked(monkeypatch):
    monkeypatch.setattr(interlock, "VERIFIABLE_SUBJECTS", {"COMP", "CIT"})
    assert check("COMP 282", ["COMP 182"]) == (True, "Eligible")
    assert not check("COMP 322", [])[0]
    assert not check("COMP 322", ["ECE 422", "ECE 425"])[0]
    assert check("COMP 322", ["COMP 222"])[0]
