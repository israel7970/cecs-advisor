import pytest
from pydantic import ValidationError

from src.catalog_schema import CatalogCourse, CatalogData
from src.parse_requirements import (
    CATALOG_JSON,
    check_references,
    parse_all,
    parse_clause,
    parse_requirements,
)
from src.requirements_schema import CourseRequirements, RequirementClause

C = "\u201cC-\u201d"


def make_course(course_id, text, referenced=None):
    subject, rest = course_id.split(" ", 1)
    return CatalogCourse(
        course_id=course_id,
        subject=subject,
        number=int(rest[:3]),
        title="Placeholder title",
        units_text="3",
        units_kind="fixed",
        units_min=3,
        units_max=3,
        level_band="upper_division",
        requirements_text=text,
        referenced_courses=referenced or [],
        description="Placeholder description.",
        url="https://example.org/course",
        catalog_year="2026-2027",
    )


def parse(course_id, text):
    return parse_requirements(make_course(course_id, text))


def test_simple_and_with_a_minimum_grade():
    result = parse("COMP 222", f"Prerequisites: Grade of {C} or better in COMP 122/L and COMP 182/L.")
    assert result.status == "parsed"
    (clause,) = result.prerequisites
    assert clause.alternatives == [["COMP 122/L", "COMP 182/L"]]
    assert clause.min_grade == "C-"


def test_comma_list_ending_in_or_means_or():
    text = f"Prerequisite: Grade of {C} or better in MATH 102, MATH 103, MATH 150A or MATH 255A."
    (clause,) = parse("COMP 110/L", text).prerequisites
    assert clause.alternatives == [["MATH 102"], ["MATH 103"], ["MATH 150A"], ["MATH 255A"]]


def test_each_of_means_and():
    text = f"Prerequisites: Grade of {C} or better in each of COMP 182/L, MATH 150A, and PHIL 230. Corequisite: COMP 256L."
    result = parse("COMP 256/L", text)
    assert result.status == "parsed"
    assert result.prerequisites[0].alternatives == [["COMP 182/L", "MATH 150A", "PHIL 230"]]
    assert result.corequisites[0].alternatives == [["COMP 256L"]]


def test_any_of_means_or():
    text = f"Prerequisites: Grade of {C} or better in COMP 282; Grade of {C} or better in any of COMP 256/L, MATH 320, or MATH 326."
    first, second = parse("COMP 482", text).prerequisites
    assert first.alternatives == [["COMP 282"]]
    assert second.alternatives == [["COMP 256/L"], ["MATH 320"], ["MATH 326"]]


def test_parentheses_group_an_or_inside_an_and():
    text = f"Prerequisites: Grade of {C} or better in each of COMP 182/L and (MATH 103 or MATH 150A or MATH 255A)."
    result = parse("CIT 256", text)
    assert result.status == "parsed"
    assert result.prerequisites[0].alternatives == [
        ["COMP 182/L", "MATH 103"],
        ["COMP 182/L", "MATH 150A"],
        ["COMP 182/L", "MATH 255A"],
    ]


def test_mixed_and_or_without_parentheses_is_flagged_as_an_assumption():
    text = f"Prerequisite: {C} or better in COMP 222 or CIT 210/L, or ECE 422 and ECE 425/L. Corequisite: COMP 322L."
    result = parse("COMP 322/L", text)
    assert result.prerequisites[0].alternatives == [["COMP 222"], ["CIT 210/L"], ["ECE 422", "ECE 425/L"]]
    assert result.status == "assumed"
    assert any("binding tighter" in reason for reason in result.review_reasons)


def test_bare_comma_list_is_read_as_and_but_flagged():
    result = parse("COMP 585", "Prerequisites: COMP 322/L, COMP 380/L.")
    assert result.prerequisites[0].alternatives == [["COMP 322/L", "COMP 380/L"]]
    assert result.status == "assumed"


def test_grade_stated_after_the_courses():
    text = "Prerequisites: Completion of MATH 340 or MATH 341 with a grade of \u201cC\u201d or better; COMP 502."
    first, second = parse("COMP 639", text).prerequisites
    assert first.alternatives == [["MATH 340"], ["MATH 341"]]
    assert first.min_grade == "C"
    assert second.min_grade is None


def test_or_equivalent_sets_a_flag_and_stays_parsed():
    text = "Prerequisites: COMP 380/L or equivalent; MATH 340 or MATH 341 or equivalent."
    result = parse("COMP 541", text)
    assert result.status == "parsed"
    assert all(clause.allows_equivalent for clause in result.prerequisites)
    assert result.prerequisites[1].alternatives == [["MATH 340"], ["MATH 341"]]


def test_non_course_conditions_are_typed():
    text = f"Prerequisites: {C} or better in CIT 270/L or COMP 282; and GE Basic Skills Section A1 Oral Communication. Corequisite: COMP 380L."
    result = parse("COMP 380/L", text)
    assert result.status == "parsed"
    assert result.prerequisites[1].kind == "non_course"
    assert result.prerequisites[1].non_course_type == "ge_requirement"


def test_standing_and_approval_are_separate_clauses():
    result = parse("COMP 494A-C", "Prerequisites: Junior standing or above in major; Prior approval of the department.")
    assert [c.non_course_type for c in result.prerequisites] == ["standing", "consent"]
    assert result.status == "parsed"


def test_lab_corequisite_goes_to_corequisites():
    result = parse("CIT 101/L", "Corequisite: CIT 101L.")
    assert result.prerequisites == []
    assert result.corequisites[0].alternatives == [["CIT 101L"]]


def test_pre_or_corequisite_has_its_own_list():
    result = parse("COMP 999", "Prerequisite: COMP 182/L. Pre/Corequisite: MATH 444.")
    assert result.prerequisites[0].alternatives == [["COMP 182/L"]]
    assert result.pre_or_corequisites[0].alternatives == [["MATH 444"]]


def test_recommended_text_is_kept_but_never_enforced():
    text = "Prerequisites: COMP 380/L; MATH 340. Recommended Preparatory: Knowledge of Python programming."
    result = parse("COMP 589", text)
    assert result.recommended_text == "Recommended Preparatory: Knowledge of Python programming"
    assert len(result.prerequisites) == 2
    assert result.status == "parsed"


def test_subgroup_rule_makes_the_course_unparsed_but_keeps_the_main_rule():
    text = f"Prerequisites: Grades of {C} or better in COMP 380/L and MATH 340. For Data Science Minors, Prerequisite: COMP 182/L, Pre/Corequisite: MATH 444."
    result = parse("COMP 442", text)
    assert result.status == "unparsed"
    assert result.conditional_text.startswith("For Data Science Minors")
    assert result.prerequisites[0].alternatives == [["COMP 380/L", "MATH 340"]]


def test_clause_starting_with_or_is_an_unparsed_alternative():
    text = "Prerequisites: COMP 442 or COMP 542; MATH 340 or equivalent; or instructor\u2019s consent."
    result = parse("COMP 646", text)
    assert result.status == "unparsed"
    assert result.prerequisites[-1].kind == "unparsed"
    assert result.prerequisites[0].alternatives == [["COMP 442"], ["COMP 542"]]


def test_course_mixed_with_placement_wording_is_unparsed():
    text = "Prerequisite: Multiple Measures Placement in GE-level Mathematics, or credit in MATH 093 or MATH 196QR or equivalent."
    result = parse("COMP 102/L", text)
    assert result.status == "unparsed"
    assert result.prerequisites[0].kind == "unparsed"


def test_two_kinds_of_non_course_condition_in_one_clause_is_unparsed():
    clause, problems, _ = parse_clause("Admission to M.S. in Data Science, or instructor consent")
    assert clause.kind == "unparsed"
    assert "several kinds" in problems[0]


def test_text_before_the_first_label_is_unparsed():
    result = parse("COMP 100", "Not open to Computer Science majors.")
    assert result.status == "unparsed"
    assert result.other_text == "Not open to Computer Science majors."


@pytest.mark.parametrize(
    "text",
    [
        "COMP 110 COMP 122",
        "COMP 110, (COMP 122 or COMP 182/L)",
        "(COMP 110 or COMP 122",
        "COMP 110 and",
        '\u201cA+\u201d or better in COMP 110/L',
    ],
)
def test_malformed_clauses_are_unparsed_not_guessed(text):
    clause, problems, _ = parse_clause(text)
    assert clause.kind == "unparsed"
    assert clause.alternatives == []
    assert problems


def test_too_many_alternatives_is_unparsed():
    groups = [" or ".join(f"MATH {base + i}" for i in range(5)) for base in (100, 200, 300)]
    clause, problems, _ = parse_clause(" and ".join(f"({group})" for group in groups))
    assert clause.kind == "unparsed"
    assert "alternatives" in problems[0]


def test_cross_check_reports_a_linked_course_that_the_parse_lost():
    course = make_course("COMP 380/L", "Prerequisites: COMP 282.", referenced=["COMP 282", "MATH 999"])
    problems = check_references(course, parse_requirements(course))
    assert problems == ["COMP 380/L: linked course MATH 999 is not accounted for in the parsed rules"]


def test_cross_check_is_clean_when_everything_is_accounted_for():
    course = make_course("COMP 380/L", "Prerequisites: COMP 282 or CIT 270/L.", referenced=["COMP 282", "CIT 270/L"])
    assert check_references(course, parse_requirements(course)) == []


def test_status_and_reasons_must_agree():
    with pytest.raises(ValidationError):
        CourseRequirements(course_id="COMP 110/L", requirements_text="x", status="assumed")
    with pytest.raises(ValidationError):
        CourseRequirements(course_id="COMP 110/L", requirements_text="x", status="parsed", review_reasons=["why"])


def test_unparsed_clause_cannot_carry_structured_data():
    with pytest.raises(ValidationError):
        RequirementClause(text="x", kind="unparsed", alternatives=[["COMP 110/L"]])


def test_real_catalog_loses_nothing_when_present():
    if not CATALOG_JSON.exists():
        pytest.skip("no parsed catalog on this machine")
    catalog = CatalogData.model_validate_json(CATALOG_JSON.read_text(encoding="utf-8"))
    results, problems = parse_all(catalog.courses)
    assert problems == []
    for course, result in zip(catalog.courses, results):
        if course.requirements_text:
            kept = (
                result.prerequisites or result.corequisites or result.pre_or_corequisites
                or result.recommended_text or result.conditional_text or result.other_text
            )
            assert kept, f"{course.course_id}: requirements text produced nothing"
