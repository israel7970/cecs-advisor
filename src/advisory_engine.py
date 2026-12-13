"""Module A: Personalized Advisory RAG Engine with FERPA opt-out and CRAG loop."""

from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ollama

from src.exact_retriever import ExactMatchRetriever
from src.retriever import HybridCatalogRetriever, RetrievedChunk
from src.schemas import GlobalCourseTrend, StudentDataset, StudentProfile

LOGGER = logging.getLogger(__name__)

DEFAULT_OLLAMA_MODEL = "llama3.2:3b"
COURSE_CODE_PATTERN = re.compile(r"\b([A-Z]{2,4}\s+\d{3}[A-Z]?(?:/L)?)\b")


@dataclass
class AdvisoryResult:
    """Output returned by the Module A advisory pipeline."""

    answer: str
    privacy_mode: str
    crag_triggered: bool
    rewritten_query: str | None
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    used_personal_data: bool = False


def load_student_dataset(students_path: Path) -> StudentDataset:
    """Load and validate data/students.json."""
    if not students_path.exists():
        raise FileNotFoundError(f"Students dataset not found: {students_path}")
    raw = json.loads(students_path.read_text(encoding="utf-8"))
    return StudentDataset.model_validate(raw)


def find_student_profile(dataset: StudentDataset, student_id: str | None) -> StudentProfile | None:
    """Look up a student profile by ID, returning None if not provided."""
    if not student_id:
        return None
    for student in dataset.students:
        if student.student_id == student_id:
            return student
    raise ValueError(f"Student ID '{student_id}' not found in dataset.")


def build_behavioral_context(
    student: StudentProfile | None,
    global_trends: list[GlobalCourseTrend],
    top_bottlenecks: int = 5,
) -> tuple[str, str, bool]:
    """Build behavioral context while strictly enforcing FERPA profile opt-out.

    Returns:
        (context_text, privacy_mode, used_personal_data)
    """
    sorted_trends = sorted(
        global_trends, key=lambda t: t.bottleneck_score, reverse=True
    )[:top_bottlenecks]
    trend_lines = [
        f"- {t.course_id}: bottleneck_score={t.bottleneck_score:.2f}, "
        f"avg_fill_rate={t.avg_fill_rate:.2f}, avg_waitlist={t.avg_waitlist_size}, "
        f"avg_gpa={t.avg_grade_points:.2f} ({t.note})"
        for t in sorted_trends
    ]
    global_block = "Global Institutional Course Trends (Public/Aggregate):\n" + "\n".join(
        trend_lines
    )

    if student is None:
        return global_block, "public_global_only", False

    if not student.allows_profile_sharing:
        privacy_note = (
            f"Privacy Notice: Student {student.student_id} has opted out of personal profile sharing "
            "(FERPA opt-out active). Personal transcript, GPA, and preferences are excluded; "
            "using public catalog and aggregate institutional trends only."
        )
        return f"{privacy_note}\n\n{global_block}", "ferpa_opt_out_fallback", False

    completed = sorted(student.completed_course_ids(min_grade="C-"))
    specs = ", ".join(student.preferred_specializations) or "None specified"
    personal_block = (
        f"Opted-In Student Profile ({student.student_id}):\n"
        f"- Major: {student.major} | Standing: {student.standing}\n"
        f"- Cumulative GPA: {student.cumulative_gpa if student.cumulative_gpa is not None else 'N/A'}\n"
        f"- Completed Courses (>= C-): {', '.join(completed) if completed else 'None'}\n"
        f"- Preferences: time={student.time_preference}, format={student.format_preference}, "
        f"max_units={student.max_units_per_term}, works_part_time={student.works_part_time}\n"
        f"- Preferred Specializations: {specs}"
    )
    return f"{personal_block}\n\n{global_block}", "personalized_opt_in", True


def evaluate_chunk_relevance(query: str, chunks: list[RetrievedChunk]) -> tuple[bool, float]:
    """Evaluate retrieval relevance before generation (CRAG control check).

    Uses deterministic lexical/course-code overlap plus normalized cross-encoder signal
    so it runs fast and deterministically on an 8 GB M2 MacBook Air.
    """
    if not chunks:
        return False, 0.0

    mentioned_courses = {
        " ".join(m.split()).upper() for m in COURSE_CODE_PATTERN.findall(query)
    }
    query_terms = {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", query.lower())
        if tok not in {"what", "are", "the", "for", "and", "with", "from", "how", "many", "can"}
    }

    best_score = 0.0
    for chunk in chunks[:3]:
        haystack_upper = chunk.text.upper()
        haystack_lower = chunk.text.lower()
        code_hit = 0.6 if any(code in haystack_upper for code in mentioned_courses) else 0.0
        term_overlap = (
            sum(1 for t in query_terms if t in haystack_lower) / max(1, len(query_terms))
        ) * 0.4
        ce_bonus = 0.0
        if chunk.rerank_score is not None:
            ce_bonus = max(0.0, min(0.35, (chunk.rerank_score + 2.0) / 20.0))
        score = min(1.0, code_hit + term_overlap + ce_bonus)
        if score > best_score:
            best_score = score

    is_relevant = best_score >= 0.45
    return is_relevant, round(best_score, 3)


def rewrite_query_for_catalog(query: str) -> str:
    """Rewrite a query to surface catalog rules, prerequisites, and course specifications."""
    codes = [" ".join(m.split()).upper() for m in COURSE_CODE_PATTERN.findall(query)]
    cleaned = re.sub(r"[^\w\s/+-]", " ", query)
    tokens = [
        w
        for w in cleaned.split()
        if w.lower() not in {"my", "me", "please", "tell", "about", "the", "a", "an"}
    ]
    base = " ".join(tokens).strip() or query.strip()
    if codes:
        return f"{' '.join(codes)} {base} prerequisites corequisites units CSUN catalog"
    return f"{base} CSUN computer science catalog requirements prerequisites"


class AdvisoryRAGEngine:
    """End-to-end Module A advising engine with CRAG and FERPA-aware context."""

    def __init__(
        self,
        retriever: HybridCatalogRetriever | None = None,
        students_path: Path = Path("data/students.json"),
        ollama_model: str = DEFAULT_OLLAMA_MODEL,
        relevance_threshold: float = 0.45,
    ) -> None:
        self.retriever = retriever or ExactMatchRetriever()
        self.student_dataset = load_student_dataset(students_path)
        self.ollama_model = ollama_model
        self.relevance_threshold = relevance_threshold

    def _synthesize_with_ollama(
        self, query: str, catalog_context: str, behavioral_context: str
    ) -> str:
        """Generate a grounded answer using local Ollama."""
        system_prompt = (
            "You are a CSUN Computer Science and Engineering academic advisor. "
            "Answer strictly using the provided Catalog Context and Behavioral Context. "
            "Never invent course codes, units, or prerequisites that are not in the context. "
            "If information is missing from the context, state clearly that it is not in the provided catalog data. "
            "If FERPA opt-out is active, never reference personal student records."
        )
        user_prompt = (
            f"Student Question: {query}\n\n"
            f"=== CATALOG CONTEXT ===\n{catalog_context}\n\n"
            f"=== BEHAVIORAL & PRIVACY CONTEXT ===\n{behavioral_context}"
        )
        try:
            response = ollama.chat(
                model=self.ollama_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                options={"temperature": 0.1},
            )
            content = response.get("message", {}).get("content", "").strip()
            if not content:
                raise RuntimeError("Ollama returned an empty response.")
            return content
        except Exception as exc:
            LOGGER.error("Ollama generation failed (%s): %s", self.ollama_model, exc)
            raise RuntimeError(
                f"Local LLM generation failed with model '{self.ollama_model}'. "
                "Ensure Ollama is running and the model is pulled."
            ) from exc

    def advise(
        self,
        query: str,
        student_id: str | None = None,
        top_k: int = 4,
        use_llm: bool = True,
    ) -> AdvisoryResult:
        """Run retrieval -> CRAG relevance/rewrite check -> FERPA context -> response."""
        student = find_student_profile(self.student_dataset, student_id)
        behavioral_ctx, privacy_mode, used_personal = build_behavioral_context(
            student=student,
            global_trends=self.student_dataset.global_trends,
        )

        chunks = self.retriever.retrieve(query=query, top_k=top_k, use_reranker=True)
        is_relevant, score = evaluate_chunk_relevance(query=query, chunks=chunks)
        crag_triggered = False
        rewritten: str | None = None

        if not is_relevant or score < self.relevance_threshold:
            crag_triggered = True
            rewritten = rewrite_query_for_catalog(query)
            LOGGER.info(
                "CRAG triggered (score=%.3f < %.3f). Rewriting query to: %s",
                score,
                self.relevance_threshold,
                rewritten,
            )
            chunks = self.retriever.retrieve(query=rewritten, top_k=top_k, use_reranker=True)

        catalog_ctx = "\n\n---\n\n".join(
            f"[{c.title}]\n{c.text}" for c in chunks
        )

        if not use_llm:
            summary_answer = (
                f"[Retrieval-Only Mode | privacy={privacy_mode} | crag={crag_triggered}]\n"
                f"Top retrieved sources: {', '.join(c.title for c in chunks)}"
            )
            return AdvisoryResult(
                answer=summary_answer,
                privacy_mode=privacy_mode,
                crag_triggered=crag_triggered,
                rewritten_query=rewritten,
                retrieved_chunks=chunks,
                used_personal_data=used_personal,
            )

        answer = self._synthesize_with_ollama(
            query=query, catalog_context=catalog_ctx, behavioral_context=behavioral_ctx
        )
        return AdvisoryResult(
            answer=answer,
            privacy_mode=privacy_mode,
            crag_triggered=crag_triggered,
            rewritten_query=rewritten,
            retrieved_chunks=chunks,
            used_personal_data=used_personal,
        )


def main() -> None:
    """CLI runner for testing AdvisoryRAGEngine."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description="Run Module A AdvisoryRAGEngine.")
    parser.add_argument("--query", type=str, required=True, help="Advising question.")
    parser.add_argument("--student-id", type=str, default=None, help="Optional student ID (e.g., S00001).")
    parser.add_argument("--model", type=str, default=DEFAULT_OLLAMA_MODEL, help="Ollama 3B model.")
    parser.add_argument("--no-llm", action="store_true", help="Test retrieval + CRAG + FERPA without Ollama.")
    args = parser.parse_args()

    try:
        engine = AdvisoryRAGEngine(ollama_model=args.model)
        result = engine.advise(
            query=args.query, student_id=args.student_id, use_llm=not args.no_llm
        )
        print(f"Privacy mode: {result.privacy_mode} | Used personal data: {result.used_personal_data}")
        print(f"CRAG triggered: {result.crag_triggered} | Rewritten query: {result.rewritten_query}")
        print("-" * 60)
        print(result.answer)
    except (OSError, FileNotFoundError, RuntimeError, ValueError) as exc:
        LOGGER.error("Advisory engine error: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
