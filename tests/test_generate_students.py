import pytest

from src.generate_students import DEFAULT_CATALOG, build_dataset, load_catalog
from src.schemas import GRADE_POINTS

SEASON_ORDER = {"Winter": 0, "Spring": 1, "Summer": 2, "Fall": 3}


def term_key(term: str) -> tuple[int, int]:
    season, year = term.split()
    return (int(year), SEASON_ORDER[season])


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(DEFAULT_CATALOG)


@pytest.fixture(scope="module")
def dataset(catalog):
    return build_dataset(catalog, seed=42, count=500)


def test_same_seed_is_deterministic(catalog):
    first = build_dataset(catalog, seed=7, count=50)
    second = build_dataset(catalog, seed=7, count=50)
    assert first.model_dump_json() == second.model_dump_json()


def test_different_seed_differs(catalog):
    first = build_dataset(catalog, seed=7, count=50)
    second = build_dataset(catalog, seed=8, count=50)
    assert first.model_dump_json() != second.model_dump_json()


def test_student_count_and_unique_ids(dataset):
    assert len(dataset.students) == 500
    assert len({s.student_id for s in dataset.students}) == 500


def test_prerequisites_respected_in_every_transcript(dataset, catalog):
    for student in dataset.students:
        for entry in student.transcript:
            course = catalog[entry.course_id]
            earlier = [e for e in student.transcript if term_key(e.term) < term_key(entry.term)]
            best = {}
            for prior in earlier:
                if prior.grade in GRADE_POINTS:
                    best[prior.course_id] = max(best.get(prior.course_id, 0.0), GRADE_POINTS[prior.grade])
            for group in course.prerequisites:
                assert any(
                    cid in best and best[cid] >= GRADE_POINTS[catalog[cid].min_prereq_grade]
                    for cid in group
                ), f"{student.student_id} took {entry.course_id} without {group}"


def test_opt_out_mix_is_realistic(dataset):
    share = sum(1 for s in dataset.students if s.allows_profile_sharing) / len(dataset.students)
    assert 0.65 <= share <= 0.85


def test_every_catalog_course_has_a_trend(dataset, catalog):
    assert {t.course_id for t in dataset.global_trends} == set(catalog)


def test_top_bottleneck_is_a_real_catalog_course_with_a_positive_score(dataset, catalog):
    top = max(dataset.global_trends, key=lambda t: t.bottleneck_score)
    assert top.course_id in catalog
    assert top.bottleneck_score > 0
