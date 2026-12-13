from pathlib import Path
import pytest

from src.advisory_engine import (
    build_behavioral_context,
    evaluate_chunk_relevance,
    load_student_dataset,
    rewrite_query_for_catalog,
)
from src.retriever import RetrievedChunk


def test_ferpa_opt_out_excludes_personal_data():
    students_path = Path("data/students.json")
    if not students_path.exists():
        pytest.skip("students.json not found.")

    ds = load_student_dataset(students_path)
    opted_out = next((s for s in ds.students if not s.allows_profile_sharing), None)
    assert opted_out is not None

    ctx, mode, used_personal = build_behavioral_context(opted_out, ds.global_trends)
    assert mode == "ferpa_opt_out_fallback"
    assert used_personal is False
    assert opted_out.student_id not in ctx or "opted out" in ctx.lower()
    assert "Global Institutional Course Trends" in ctx


def test_crag_relevance_and_rewrite():
    low_chunk = RetrievedChunk(
        chunk_id="c1",
        doc_type="course",
        title="COMP 100: Computers: Their Impact and Use",
        text="General introduction to computing concepts.",
        metadata={},
        rrf_score=0.01,
        rerank_score=-4.5,
    )
    ok, score = evaluate_chunk_relevance("What are the prerequisites for COMP 380/L?", [low_chunk])
    assert ok is False
    assert score < 0.45

    rewritten = rewrite_query_for_catalog("What are the prerequisites for COMP 380/L?")
    assert "COMP 380/L" in rewritten
    assert "prerequisites" in rewritten.lower()
