import pytest

from src.exact_retriever import ExactMatchRetriever, mentions_program, query_codes
from src.retriever import HybridCatalogRetriever, RetrievedChunk


def item(chunk_id, doc_type, title, **metadata):
    return {"chunk_id": chunk_id, "doc_type": doc_type, "title": title, "text": title, "metadata": metadata}


def ranked(chunk):
    return RetrievedChunk(chunk["chunk_id"], chunk["doc_type"], chunk["title"], chunk["text"], chunk["metadata"], 0.01)


CHUNKS = [
    item("c110", "course", "COMP 110/L: Intro", course_id="COMP 110/L"),
    item("c111", "course", "COMP 111A/L: Intro A", course_id="COMP 111A/L"),
    item("c442", "course", "COMP 442: ML", course_id="COMP 442"),
    item("s1", "program_section", "CS - 1. Lower Division Required Courses", program_title="Computer Science", section_heading="1. Lower Division Required Courses (38-40 units)"),
    item("s3", "program_section", "CS - 3. Upper Division Required Courses", program_title="Computer Science", section_heading="3. Upper Division Required Courses (29 units)"),
    item("s4", "program_section", "CS - 4. Electives", program_title="Computer Science", section_heading="4. Upper Division Electives (15 units)"),
    item("t1", "program_section", "CIT - 1. Lower Division Required Courses", program_title="Computer Information Technology", section_heading="1. Lower Division Required Courses (26-28 units)"),
]


@pytest.fixture
def retriever(monkeypatch):
    instance = object.__new__(ExactMatchRetriever)
    instance.chunks = CHUNKS
    instance._build_exact_indexes()
    monkeypatch.setattr(HybridCatalogRetriever, "retrieve", lambda self, query, top_k=5, candidate_k=12, use_reranker=True: [ranked(CHUNKS[1]), ranked(CHUNKS[5])][:top_k])
    return instance


def ids(chunks):
    return [c.chunk_id for c in chunks]


def test_named_course_comes_first_even_when_ranking_misses_it(retriever):
    assert ids(retriever.retrieve("What is the official title of COMP 110?", top_k=2))[0] == "c110"


def test_course_missing_from_candidates_is_still_found(retriever):
    assert "c442" in ids(retriever.retrieve("title of COMP 442", top_k=2))


def test_required_sections_are_added_for_a_named_program(retriever):
    result = ids(retriever.retrieve("Which mathematics courses are required for the Computer Science major?", top_k=4))
    assert "s1" in result and "s3" in result
    assert "t1" not in result


def test_cit_alias_selects_the_cit_program(retriever):
    result = ids(retriever.retrieve("What courses are required for the CIT major?", top_k=4))
    assert "t1" in result and "s1" not in result


def test_unrelated_question_is_left_alone(retriever):
    assert ids(retriever.retrieve("Tell me about electives", top_k=2)) == ["c111", "s4"]


def test_no_duplicates(retriever):
    result = ids(retriever.retrieve("COMP 111A and COMP 110", top_k=4))
    assert len(result) == len(set(result))


def test_helpers():
    assert query_codes("comp 110/L and CIT 101 and comp 110") == ["COMP 110", "CIT 101"]
    assert mentions_program("Computer Science, B.S.", "the computer science major")
    assert not mentions_program("Computer Science", "information technology")


def test_program_overview_is_added_for_unit_and_grade_questions(monkeypatch):
    chunks = CHUNKS + [item("o1", "program_overview", "CS Overview", program_title="Computer Science")]
    instance = object.__new__(ExactMatchRetriever)
    instance.chunks = chunks
    instance._build_exact_indexes()
    monkeypatch.setattr(HybridCatalogRetriever, "retrieve", lambda self, query, top_k=5, candidate_k=12, use_reranker=True: [ranked(CHUNKS[1])])
    result = ids(instance.retrieve("How many total units are required for the B.S. in Computer Science?", top_k=4))
    assert "o1" in result
    assert "o1" not in ids(instance.retrieve("Tell me about COMP 110", top_k=4))
