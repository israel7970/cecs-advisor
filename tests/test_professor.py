from src.professor import extract_name, is_professor_request, professor_answer
from tests.test_real_solver import make, sec


def term(tmp_path):
    rows = [sec("COMP 182", "01", "10001", ["Mon", "Wed"], 540, 615), sec("COMP 182L", "01", "10002", ["Fri"], 540, 600, "LAB"),
            sec("COMP 282", "01", "10003", ["Tue"], 540, 600)]
    rows[0]["instructor"], rows[0]["instructor_is_staff"] = "Tasrin,Tasmia", False
    rows[1]["instructor"], rows[1]["instructor_is_staff"] = "Tasrin,Tasmia", False
    rows[2]["instructor"], rows[2]["instructor_is_staff"] = "Hsu,Wen Chin", False
    data = make(rows)
    (tmp_path / "term_2030_fall.json").write_text(data.model_dump_json(), encoding="utf-8")
    return tmp_path


def test_name_extraction():
    assert extract_name("what classes does Tasmia Tasrin teach this semester?") == "Tasmia Tasrin"
    assert extract_name("Which courses is Professor Hsu teaching?") == "Hsu"
    assert extract_name("classes taught by Dr. Tasrin this term") == "Tasrin"
    assert extract_name("What are the prerequisites for COMP 182?") is None


def test_intent_flags():
    assert is_professor_request("what classes does Tasmia Tasrin teach this semester?")
    assert is_professor_request("Who is teaching COMP 182?")
    assert not is_professor_request("What are the prerequisites for COMP 182?")


def test_lists_a_professors_sections_and_handles_unknown(tmp_path):
    d = term(tmp_path)
    text = professor_answer("what classes does Tasmia Tasrin teach in Fall 2030?", "Fall 2030", d)
    assert "COMP 182 " in text and "COMP 182L" in text and "COMP 282" not in text and "teaches 2 sections" in text
    assert "couldn't find" in professor_answer("what classes does Nobody Person teach?", "Fall 2030", d)
    assert "Hsu, Wen Chin" in professor_answer("who teaches COMP 282?", "Fall 2030", d)


def test_cit_career_search_uses_information_technology_wording():
    from src.research import answer_research
    seen = []

    def fake(query):
        seen.append(query)
        return [{"title": "IT careers", "href": "https://example.org", "body": "cybersecurity and system administration"}]

    answer_research("what careers can I pursue and which classes matter?", None, "Information Technology", fake)
    assert all("information technology" in q for q in seen)
