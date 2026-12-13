from src.real_schedule_panel import try_chat_schedule


def test_no_codes_gives_guidance():
    assert "name the courses" in try_chat_schedule("build me a schedule", "Fall 2026")


def test_missing_term_says_so():
    assert "No class-search schedule has been imported" in try_chat_schedule("schedule COMP 182", "Fall 2099")
