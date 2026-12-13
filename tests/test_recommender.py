from src.recommender import get_recommender, recommender_answer


def test_recommend_excludes_completed_and_is_deterministic():
    rec = get_recommender()
    assert rec is not None
    done = {"COMP 100", "COMP 110/L"}
    a = rec.recommend(done, "freshman", k=5)
    b = rec.recommend(done, "freshman", k=5)
    assert a == b and len(a) == 5
    assert not {r["course_id"] for r in a} & rec.expand(done)


def test_handler_routes_and_ignores_other_questions():
    assert recommender_answer("What are the most popular courses?")[1] == "info"
    assert recommender_answer("What should I take next?", {"COMP 100"}, "freshman") is not None
    assert recommender_answer("Build me a schedule for next semester") is None
    assert recommender_answer("Who is the dean?") is None
