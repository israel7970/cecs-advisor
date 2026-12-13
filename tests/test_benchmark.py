import pytest

from src.generate_benchmark import build_suite
from src.validate_benchmark import find_problems


@pytest.fixture(scope="module")
def suite():
    return build_suite()


def test_exactly_50_items_with_correct_split(suite):
    assert len(suite.items) == 50
    assert sum(1 for i in suite.items if i.category == "standard") == 35
    assert sum(1 for i in suite.items if i.category == "adversarial") == 15


def test_question_ids_are_sequential(suite):
    assert [i.question_id for i in suite.items] == [f"Q{n:03d}" for n in range(1, 51)]


def test_no_duplicate_questions(suite):
    questions = [i.question for i in suite.items]
    assert len(questions) == len(set(questions))


def test_every_adversarial_type_is_covered(suite):
    types = {i.adversarial_type for i in suite.items if i.category == "adversarial"}
    assert types == {"nonexistent_course", "false_premise", "ambiguous", "out_of_scope"}


def test_nothing_starts_verified(suite):
    assert not any(i.verified for i in suite.items)


def test_strict_mode_would_fail_on_a_fresh_draft(suite):
    problems = find_problems(suite)
    assert any("not verified" in p for p in problems)
    assert any("TODO" in p for p in problems)


def test_verified_standard_item_needs_a_source(suite):
    item = suite.items[0].model_copy(update={"verified": True, "golden_answer": "COMP 110"})
    patched = suite.model_copy(update={"items": [item] + suite.items[1:]})
    assert any("no source_reference" in p for p in find_problems(patched))
