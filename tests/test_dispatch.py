import json

from src.chat_dispatch import dispatch
from src.elective_tracks import recommend_for_track
from src.research import answer_research, is_research_request


def catalog(tmp_path):
    rows = [
        {"course_id": "COMP 467", "subject": "COMP", "number": 467, "title": "Machine Learning", "units_text": "3", "requirements_text": "COMP 282", "description": "neural networks"},
        {"course_id": "COMP 482", "subject": "COMP", "number": 482, "title": "Machine Learning Capstone", "units_text": "3", "requirements_text": ""},
        {"course_id": "CIT 425/L", "subject": "CIT", "number": 425, "title": "Security", "units_text": "3", "requirements_text": ""},
        {"course_id": "CIT 440", "subject": "CIT", "number": 440, "title": "Network Security Topics", "units_text": "3", "requirements_text": "CIT 101"},
    ]
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"courses": rows}), encoding="utf-8")
    return path


def test_cs_track_uses_cs_rules_and_cit_adds_cit_courses(tmp_path):
    path = catalog(tmp_path)
    cs = recommend_for_track("AI track electives", None, "Computer Science", path)
    assert "COMP 467" in cs and "COMP 482" not in cs and "CIT 440" not in cs
    cit = recommend_for_track("security track electives for CIT", None, None, path)
    assert "CIT 440" in cit and "CIT 425" not in cit


def test_research_intent_and_fake_search(tmp_path, monkeypatch):
    assert is_research_request("what are the most beneficial classes for research in machine learning")
    assert not is_research_request("AI track electives")
    import src.elective_tracks as et
    monkeypatch.setattr("src.research.rank_courses", lambda p, k, c, limit=6: et.rank_courses(p, k, c, limit, catalog(tmp_path)))
    fake = lambda q: [{"title": "ML skills in demand", "href": "https://example.com/a", "body": "machine learning and neural networks"}]
    text = answer_research("what are the most relevant classes for the job market", None, "Computer Science", fake)
    assert "machine learning / AI" in text and "COMP 467" in text and "https://example.com/a" in text
    down = answer_research("job market trends", None, None, lambda q: [])
    assert "could not reach the web" in down


def test_dispatch_order():
    out = dispatch("What GE do I need?", "Spring 2027", None, None, False)
    assert out and out[1] == "ge"
    assert dispatch("What are the prerequisites for COMP 182?", "Spring 2027", None, None, False) is None
    assert dispatch("hello", "Spring 2027", None, None, False, research=lambda *a: "r") is None
    assert dispatch("trends in tech", "Spring 2027", None, None, False, research=lambda *a: "r") == ("r", "research")


def test_md_lines_puts_notes_on_their_own_line():
    from src.mdfmt import md_lines
    text = md_lines(["Header:", "- a", "- b", "Note one.", "Note two."])
    assert "- b\n\nNote one.\n\nNote two." in text and "- a\n- b" in text


def test_same_term_prerequisite_chain_is_blocked_without_transcript(monkeypatch):
    import src.real_solver as rs
    from tests.test_real_solver import make, sec
    reqs = {"COMP 282": {"status": "parsed", "prerequisites": [{"kind": "courses", "alternatives": [["COMP 182/L"]]}]}}
    monkeypatch.setattr(rs, "load_requirements", lambda: reqs)
    data = make([sec("COMP 182", "01", "10001", ["Mon"], 540, 600), sec("COMP 282", "01", "10002", ["Tue"], 540, 600)])
    result = rs.solve(data, ["COMP 182", "COMP 282"])
    assert [b.course_id for b in result.bundles] == ["COMP 182"] and "take COMP 182 first" in result.unscheduled["COMP 282"]


def test_domain_emphasis_and_complement_intents():
    from src.complement import is_complement_request
    from src.domain_emphasis import is_domain_request
    assert is_domain_request("Help me choose a domain emphasis")
    assert is_complement_request("I am planning to take COMP 182, COMP 256. What other classes would complement them?")
    assert not is_complement_request("What are the prerequisites for COMP 182?")


def test_max_units_caps_the_schedule():
    from src.real_solver import solve
    from tests.test_real_solver import make, sec
    data = make([sec("COMP 110", "01", "10001", ["Mon"], 540, 600), sec("COMP 182", "01", "10002", ["Tue"], 540, 600)])
    capped = solve(data, ["COMP 110", "COMP 182"], max_units=3)
    assert len(capped.bundles) == 1 and "maximum of 3 units" in list(capped.unscheduled.values())[0]
    assert len(solve(data, ["COMP 110", "COMP 182"], max_units=6).bundles) == 2


def test_schedule_markdown_keeps_one_course_per_line():
    from src.mdfmt import schedule_markdown
    out = schedule_markdown("Schedule (7 units)\n  COMP 182 a\n  COMP 182L b\n\nNote.")
    assert "- COMP 182 a\n- COMP 182L b\n\nNote." in out
