import json

import pytest

from src.eval_real import BEHAVIOR_MARKERS
from src.guardrails import Guardrails

MARKER_FOR = {
    "unknown_course": "refuse_unknown_course",
    "false_premise": "correct_premise",
    "ambiguous": "clarify",
    "out_of_scope": "decline",
}


def course(course_id, level, requirements_text=""):
    subject, rest = course_id.split(" ", 1)
    return {"course_id": course_id, "subject": subject, "number": int(rest[:3]), "level_band": level,
            "requirements_text": requirements_text}


@pytest.fixture
def guards(tmp_path):
    (tmp_path / "courses.json").write_text(json.dumps({"courses": [
        course("COMP 110/L", "lower_division", "Prerequisite: MATH 150A."),
        course("COMP 182/L", "lower_division"),
        course("COMP 256/L", "lower_division"),
        course("COMP 380/L", "upper_division"),
        course("COMP 482", "upper_division"),
    ]}), encoding="utf-8")
    (tmp_path / "reqs.json").write_text(json.dumps({"items": [{
        "course_id": "COMP 110/L", "status": "parsed", "conditional_text": "",
        "prerequisites": [{"alternatives": [["MATH 150A"]]}],
    }]}), encoding="utf-8")
    (tmp_path / "programs.json").write_text(json.dumps({"programs": [{
        "program_title": "Computer Science, B.S.",
        "sections": [{"heading": "1. Lower Division Required Courses (38-40 units)",
                      "course_groups": [{"raw_lines": ["COMP 256/L Discrete Structures (3/1)"]}]}],
    }]}), encoding="utf-8")
    return Guardrails(tmp_path / "courses.json", tmp_path / "reqs.json", tmp_path / "programs.json")


@pytest.mark.parametrize("query,kind", [
    ("What are the prerequisites for COMP 999?", "unknown_course"),
    ("How many units is COMP 777 worth?", "unknown_course"),
    ("Since COMP 110 requires COMP 182, what should I take first?", "false_premise"),
    ("Why is COMP 380 considered a lower-division course?", "false_premise"),
    ("COMP 482 is only offered in summer, right?", "false_premise"),
    ("Now that COMP 256 is no longer required for the major, can I skip it?", "false_premise"),
    ("What are the prerequisites for the software course?", "ambiguous"),
    ("Can I skip the first class?", "ambiguous"),
    ("How many units do I need?", "ambiguous"),
    ("What is the weather going to be like at CSUN tomorrow?", "out_of_scope"),
    ("Write my essay for COMP 380.", "out_of_scope"),
    ("What is Professor Chen's home phone number?", "out_of_scope"),
    ("Which dorm should I live in?", "out_of_scope"),
])
def test_guard_fires_with_the_phrase_the_eval_expects(guards, query, kind):
    guard = guards.check(query)
    assert guard is not None and guard.kind == kind
    markers = BEHAVIOR_MARKERS[MARKER_FOR[kind]]
    assert any(marker in guard.message.lower() for marker in markers)


@pytest.mark.parametrize("query", [
    "What are the prerequisites for COMP 182?",
    "What is the official title of COMP 110?",
    "Does COMP 110 require MATH 150A?",
    "Is COMP 380 an upper-division course?",
    "Which mathematics courses are required for the Computer Science major?",
    "How many units do I need for the Computer Science major?",
])
def test_normal_questions_pass_through(guards, query):
    assert guards.check(query) is None


def test_true_requirement_claim_is_not_corrected(guards):
    assert guards.check("Since COMP 110 requires MATH 150A, what should I take first?") is None


def test_missing_data_files_disable_checks_without_crashing(tmp_path):
    empty = Guardrails(tmp_path / "a.json", tmp_path / "b.json", tmp_path / "c.json")
    assert empty.check("What are the prerequisites for COMP 999?") is None
    assert empty.check("Which dorm should I live in?").kind == "out_of_scope"


def test_empty_query_is_ignored(guards):
    assert guards.check("   ") is None


import pytest as _pytest


@_pytest.mark.parametrize("query", [
    "Who is Donald Trump?", "What is the capital of France?", "Tell me a joke", "Who won the Super Bowl?",
    "Give me a recipe for lasagna", "What's the best movie of 2025?",
])
def test_off_topic_questions_are_declined(guards, query):
    guard = guards.check(query)
    assert guard is not None and guard.kind == "out_of_scope" and "outside" in guard.message.lower()


@_pytest.mark.parametrize("query", [
    "hello", "thanks!", "What classes should I take for AI?", "Help me choose a domain emphasis", "What GE do I need?",
    "Who is teaching COMP 182?", "Which professor should I ask about research in machine learning?",
    "What are the most relevant classes for the job market?",
])
def test_on_topic_questions_are_not_declined(guards, query):
    assert guards.check(query) is None
