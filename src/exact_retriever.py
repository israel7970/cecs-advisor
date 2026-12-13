"""Retriever that guarantees exact course-code and program-section hits.

Semantic ranking alone puts COMP 111A above COMP 110 for a question about
COMP 110. When a question names a course, that course's own chunk is always
included first. When it asks what a named program requires, the program's
"Required Courses" sections are included too.
"""

import re

from src.retriever import HybridCatalogRetriever, RetrievedChunk

CODE = re.compile(r"\b([A-Z]{2,4})\s?(\d{3})[A-Z]?\b")
BASE = re.compile(r"^([A-Z]{2,4}) (\d{3})")


def query_codes(query: str) -> list[str]:
    found: list[str] = []
    for subject, number in CODE.findall(query.upper()):
        base = f"{subject} {number}"
        if base not in found:
            found.append(base)
    return found


def mentions_program(program_title: str, lower_query: str) -> bool:
    name = program_title.lower().split(",")[0].strip()
    if name and name in lower_query:
        return True
    return "information technology" in name and re.search(r"\bcit\b", lower_query) is not None


def _as_chunk(item: dict, score: float) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=item["chunk_id"],
        doc_type=item["doc_type"],
        title=item["title"],
        text=item["text"],
        metadata=item["metadata"],
        rrf_score=score,
        rerank_score=None,
    )


class ExactMatchRetriever(HybridCatalogRetriever):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._build_exact_indexes()

    def _build_exact_indexes(self) -> None:
        self._course_chunks: dict[str, list[dict]] = {}
        self._required_sections: list[dict] = []
        self._overviews: list[dict] = []
        for item in self.chunks:
            meta = item["metadata"]
            if item["doc_type"] == "course":
                match = BASE.match(str(meta.get("course_id", "")))
                if match:
                    self._course_chunks.setdefault(f"{match.group(1)} {match.group(2)}", []).append(item)
            elif item["doc_type"] == "program_overview":
                self._overviews.append(item)
            elif item["doc_type"] == "program_section":
                if "required courses" in str(meta.get("section_heading", "")).lower():
                    self._required_sections.append(item)

    def retrieve(
        self, query: str, top_k: int = 5, candidate_k: int = 12, use_reranker: bool = True
    ) -> list[RetrievedChunk]:
        hits = super().retrieve(query, top_k=top_k, candidate_k=candidate_k, use_reranker=use_reranker)
        lower = query.lower()
        forced: list[RetrievedChunk] = []
        for base in query_codes(query):
            forced.extend(_as_chunk(item, 1.0) for item in self._course_chunks.get(base, []))
        if "required" in lower or "requirement" in lower:
            for item in self._required_sections:
                if mentions_program(str(item["metadata"].get("program_title", "")), lower):
                    forced.append(_as_chunk(item, 1.0))
        if any(word in lower for word in ("unit", "total", "grade", "gpa", "residen")):
            for item in self._overviews:
                if mentions_program(str(item["metadata"].get("program_title", "")), lower):
                    forced.append(_as_chunk(item, 1.0))
        seen: set[str] = set()
        merged: list[RetrievedChunk] = []
        for chunk in forced + list(hits):
            if chunk.chunk_id not in seen:
                seen.add(chunk.chunk_id)
                merged.append(chunk)
        return merged[: max(top_k, len(forced))]
