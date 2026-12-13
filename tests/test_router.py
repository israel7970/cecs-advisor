from src.router import classify_intent


def test_intent_classification():
    assert classify_intent("What are the prerequisites for COMP 380/L?") == "advisory"
    assert classify_intent("Build a Fall 2027 schedule for COMP 110 and COMP 182") == "schedule"
    assert (
        classify_intent(
            "Check prerequisites and schedule a conflict-free Fall 2027 timetable for COMP 110"
        )
        == "hybrid"
    )
