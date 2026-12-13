from src.electives import detect_track
from src.ge import ge_answer, ge_reminder, missing_areas
from src.real_schedule_panel import parse_transcript_full


def test_cs_major_courses_are_not_reported_as_ge_gaps():
    gaps = " ".join(missing_areas({"COMP 110"}, "Computer Science"))
    for area in ("Area 1B", "Area 2", "Area 5A", "Area 5B", "Area 5C", "Upper-division"):
        assert area not in gaps
    assert "Area 1A" in gaps and "Area 1C" in gaps
    assert "Area 1B" in " ".join(missing_areas({"COMP 110"}, None))
    assert "COMP 310" in ge_answer("What GE do I need?", set(), "Computer Science")


def test_ip_counts_as_passed_and_is_reported():
    passed, skipped, ip = parse_transcript_full("COMP 110 A\nCOMP 182 IP\nCOMP 256 F")
    assert passed == {"COMP 110", "COMP 182"} and ip == {"COMP 182"} and skipped == ["COMP 256"]


def test_track_detection_without_the_word_elective():
    assert detect_track("what courses should I take for the AI track") == "AI / machine learning"
    assert detect_track("security track please") == "security / networking"
    assert detect_track("game development electives") == "graphics / games"
    assert detect_track("what are the prerequisites for COMP 182") is None
