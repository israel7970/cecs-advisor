from src.ge import ge_answer, ge_reminder, missing_areas


def test_math_course_satisfies_area_2():
    gaps = missing_areas({"MATH 150A", "ENGL 115"})
    assert not any(g.startswith("Area 2") for g in gaps) and not any(g.startswith("Area 1A") for g in gaps)
    assert any(g.startswith("Area 1B") for g in gaps)


def test_reminder_is_empty_without_transcript_and_lists_gaps_with_one():
    assert ge_reminder(None) == ""
    assert "Area 1C" in ge_reminder({"COMP 110"})


def test_only_ge_questions_are_answered():
    assert ge_answer("What are the prerequisites for COMP 182?", None) is None
    assert "43 units" in ge_answer("What GE do I still need?", {"MATH 150A"})
