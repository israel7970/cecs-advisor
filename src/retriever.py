"""Hybrid BM25 + Dense (ChromaDB) retriever with RRF and Cross-Encoder re-ranking."""

from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

LOGGER = logging.getLogger(__name__)

DEFAULT_EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_CROSS_ENCODER = "cross-encoder/ms-marco-MiniLM-L-6-v2"
DEFAULT_COLLECTION = "csun_cecs_catalog_v1"


@dataclass(frozen=True)
class RetrievedChunk:
    """A single retrieved catalog or program chunk with ranking metadata."""

    chunk_id: str
    doc_type: str
    title: str
    text: str
    metadata: dict[str, Any]
    rrf_score: float
    rerank_score: float | None = None


def _tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer that keeps slash/plus/hyphen tokens."""
    tokens: list[str] = []
    for raw in re.findall(r"[a-z0-9_+/.-]+", text.lower()):
        token = raw.strip("./-")
        if not token:
            continue
        tokens.append(token)
        if "/" in token or "-" in token:
            tokens.extend(piece for piece in re.split(r"[/-]", token) if piece)
    return tokens


def build_catalog_chunks(catalog_path: Path) -> list[dict[str, Any]]:
    """Convert data/csun_catalog.json into clean retrieval chunks with metadata."""
    if not catalog_path.exists():
        raise FileNotFoundError(f"Catalog file not found: {catalog_path}")

    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Expected top-level dict in csun_catalog.json.")

    chunks: list[dict[str, Any]] = []

    for idx, course in enumerate(raw.get("courses", [])):
        if not isinstance(course, dict):
            continue
        course_id = str(course.get("course_id") or course.get("code") or f"COURSE-{idx}")
        title = str(course.get("title") or course.get("name") or course_id)
        units = course.get("units") or course.get("units_text", "")
        req_text = str(course.get("requirements_text") or course.get("prerequisites") or "").strip()
        desc = str(course.get("description") or "").strip()
        refs = course.get("referenced_courses") or []
        refs_str = ", ".join(str(r) for r in refs) if isinstance(refs, list) else str(refs)

        lines = [
            f"Course: {course_id} — {title}",
            f"Units: {units}",
        ]
        if req_text:
            lines.append(f"Prerequisites and Requirements: {req_text}")
        if refs_str:
            lines.append(f"Referenced Courses: {refs_str}")
        if desc:
            lines.append(f"Description: {desc}")

        chunk_text = "\n".join(lines)
        chunks.append(
            {
                "chunk_id": f"course::{course_id}::{idx}",
                "doc_type": "course",
                "title": f"{course_id}: {title}",
                "text": chunk_text,
                "metadata": {
                    "doc_type": "course",
                    "course_id": course_id,
                    "title": title,
                    "units": str(units),
                },
            }
        )

    for p_idx, prog in enumerate(raw.get("programs", [])):
        if not isinstance(prog, dict):
            continue
        prog_key = str(prog.get("program_key") or f"program-{p_idx}")
        prog_title = str(prog.get("program_title") or prog_key)
        overview = str(prog.get("overview") or "").strip()
        grade_reqs = prog.get("grade_requirements") or []
        totals = prog.get("summary_totals") or {}

        if overview or grade_reqs or totals:
            header_lines = [f"Program: {prog_title} ({prog_key})"]
            if overview:
                header_lines.append(f"Overview: {overview}")
            if grade_reqs:
                header_lines.append("Grade Policy: " + " ".join(str(g) for g in grade_reqs))
            if totals:
                totals_str = "; ".join(f"{k}: {v}" for k, v in totals.items())
                header_lines.append(f"Summary Totals: {totals_str}")

            chunks.append(
                {
                    "chunk_id": f"program::{prog_key}::overview",
                    "doc_type": "program_overview",
                    "title": f"{prog_title} Overview & Grade Rules",
                    "text": "\n".join(header_lines),
                    "metadata": {
                        "doc_type": "program_overview",
                        "program_key": prog_key,
                        "program_title": prog_title,
                    },
                }
            )

        for s_idx, sec in enumerate(prog.get("sections", [])):
            if not isinstance(sec, dict):
                continue
            heading = str(sec.get("heading") or f"Section {s_idx + 1}")
            stated_units = sec.get("stated_units")
            sec_lines = [f"Program: {prog_title} | Section: {heading}"]
            if stated_units:
                sec_lines.append(f"Stated Units: {stated_units}")
            for note in sec.get("policy_notes", []):
                sec_lines.append(f"Rule: {note}")
            for grp in sec.get("course_groups", []):
                if isinstance(grp, dict):
                    raw_l = grp.get("raw_lines") or []
                    if raw_l:
                        sec_lines.append("Courses: " + " | ".join(str(x) for x in raw_l))
            for opt in sec.get("numbered_options", []):
                sec_lines.append(f"Option: {opt}")

            chunks.append(
                {
                    "chunk_id": f"program::{prog_key}::sec::{s_idx}",
                    "doc_type": "program_section",
                    "title": f"{prog_title} — {heading}",
                    "text": "\n".join(sec_lines),
                    "metadata": {
                        "doc_type": "program_section",
                        "program_key": prog_key,
                        "program_title": prog_title,
                        "section_heading": heading,
                    },
                }
            )

    if not chunks:
        raise ValueError("No retrieval chunks were produced from csun_catalog.json.")
    return chunks


def reciprocal_rank_fusion(
    ranked_id_lists: list[list[str]], k: int = 60
) -> dict[str, float]:
    """Combine multiple ranked lists of chunk IDs using Reciprocal Rank Fusion."""
    if k <= 0:
        raise ValueError("RRF parameter k must be positive.")
    scores: dict[str, float] = {}
    for ranked_ids in ranked_id_lists:
        for rank_zero_idx, doc_id in enumerate(ranked_ids):
            rank = rank_zero_idx + 1
            scores[doc_id] = scores.get(doc_id, 0.0) + (1.0 / (k + rank))
    return scores


class HybridCatalogRetriever:
    """Hybrid BM25 + ChromaDB dense retriever with RRF and Cross-Encoder re-ranking."""

    def __init__(
        self,
        catalog_path: Path = Path("data/csun_catalog.json"),
        persist_dir: Path = Path("data/chroma_db"),
        collection_name: str = DEFAULT_COLLECTION,
        embed_model_name: str = DEFAULT_EMBED_MODEL,
        cross_encoder_name: str = DEFAULT_CROSS_ENCODER,
        rrf_k: int = 60,
    ) -> None:
        self.catalog_path = catalog_path
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.embed_model_name = embed_model_name
        self.cross_encoder_name = cross_encoder_name
        self.rrf_k = rrf_k

        self.chunks = build_catalog_chunks(catalog_path)
        self.chunk_by_id = {c["chunk_id"]: c for c in self.chunks}

        tokenized_corpus = [_tokenize(c["text"]) for c in self.chunks]
        self.bm25 = BM25Okapi(tokenized_corpus)

        self.embedder = SentenceTransformer(self.embed_model_name, device="cpu")
        self._cross_encoder: CrossEncoder | None = None

        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        self.collection = self.client.get_or_create_collection(name=self.collection_name)
        self._ensure_indexed()

    @property
    def cross_encoder(self) -> CrossEncoder:
        """Lazy-load cross-encoder so short queries or tests only load it when needed."""
        if self._cross_encoder is None:
            self._cross_encoder = CrossEncoder(self.cross_encoder_name, device="cpu")
        return self._cross_encoder

    def _ensure_indexed(self) -> None:
        """Index chunks into ChromaDB if the collection does not already match chunk count."""
        existing_count = self.collection.count()
        if existing_count == len(self.chunks):
            return

        if existing_count > 0:
            self.client.delete_collection(name=self.collection_name)
            self.collection = self.client.get_or_create_collection(name=self.collection_name)

        ids = [c["chunk_id"] for c in self.chunks]
        documents = [c["text"] for c in self.chunks]
        metadatas = [c["metadata"] for c in self.chunks]
        embeddings = self.embedder.encode(
            documents, batch_size=32, show_progress_bar=False, normalize_embeddings=True
        ).tolist()

        self.collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=embeddings,
        )
        LOGGER.info("Indexed %d catalog chunks into ChromaDB '%s'.", len(ids), self.collection_name)

    def _bm25_top_ids(self, query: str, top_n: int) -> list[str]:
        """Return top-N chunk IDs ranked by BM25 score."""
        tokens = _tokenize(query)
        scores = self.bm25.get_scores(tokens)
        indexed = sorted(
            ((float(scores[i]), self.chunks[i]["chunk_id"]) for i in range(len(self.chunks))),
            key=lambda pair: pair[0],
            reverse=True,
        )
        return [cid for _, cid in indexed[:top_n]]

    def _dense_top_ids(self, query: str, top_n: int) -> list[str]:
        """Return top-N chunk IDs ranked by dense vector similarity in ChromaDB."""
        q_emb = self.embedder.encode(
            [query], show_progress_bar=False, normalize_embeddings=True
        ).tolist()
        results = self.collection.query(query_embeddings=q_emb, n_results=min(top_n, len(self.chunks)))
        ids = results.get("ids") or [[]]
        return list(ids[0]) if ids and ids[0] else []

    def retrieve(
        self, query: str, top_k: int = 5, candidate_k: int = 12, use_reranker: bool = True
    ) -> list[RetrievedChunk]:
        """Retrieve top-K chunks using BM25 + Dense RRF and optional Cross-Encoder re-ranking."""
        if not query or not query.strip():
            raise ValueError("Query must be a non-empty string.")
        if top_k <= 0:
            raise ValueError("top_k must be positive.")

        pool_size = max(top_k, candidate_k)
        bm25_ids = self._bm25_top_ids(query, pool_size)
        dense_ids = self._dense_top_ids(query, pool_size)

        rrf_scores = reciprocal_rank_fusion([bm25_ids, dense_ids], k=self.rrf_k)
        merged_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[
            :pool_size
        ]

        candidates: list[RetrievedChunk] = []
        for cid in merged_ids:
            item = self.chunk_by_id[cid]
            candidates.append(
                RetrievedChunk(
                    chunk_id=cid,
                    doc_type=item["doc_type"],
                    title=item["title"],
                    text=item["text"],
                    metadata=item["metadata"],
                    rrf_score=rrf_scores[cid],
                    rerank_score=None,
                )
            )

        if use_reranker and candidates:
            pairs = [(query, cand.text) for cand in candidates]
            ce_scores = self.cross_encoder.predict(pairs, show_progress_bar=False)
            reranked: list[RetrievedChunk] = []
            for cand, raw_score in zip(candidates, ce_scores):
                reranked.append(
                    RetrievedChunk(
                        chunk_id=cand.chunk_id,
                        doc_type=cand.doc_type,
                        title=cand.title,
                        text=cand.text,
                        metadata=cand.metadata,
                        rrf_score=cand.rrf_score,
                        rerank_score=float(raw_score),
                    )
                )
            reranked.sort(
                key=lambda r: (r.rerank_score if r.rerank_score is not None else -1e9),
                reverse=True,
            )
            return reranked[:top_k]

        return candidates[:top_k]


def main() -> None:
    """CLI smoke test for HybridCatalogRetriever."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description="Query the CSUN CECS hybrid retriever.")
    parser.add_argument("--query", type=str, required=True, help="Search query.")
    parser.add_argument("--top-k", type=int, default=3, help="Number of results to display.")
    parser.add_argument("--no-rerank", action="store_true", help="Skip cross-encoder re-ranking.")
    args = parser.parse_args()

    try:
        retriever = HybridCatalogRetriever()
        hits = retriever.retrieve(
            query=args.query, top_k=args.top_k, use_reranker=not args.no_rerank
        )
        for rank, hit in enumerate(hits, start=1):
            rerank_str = (
                f"{hit.rerank_score:.4f}" if hit.rerank_score is not None else "N/A"
            )
            print(f"[{rank}] {hit.title} (rrf={hit.rrf_score:.4f}, ce={rerank_str})")
            print(hit.text[:350])
            print("-" * 60)
    except (OSError, FileNotFoundError, ValueError) as exc:
        LOGGER.error("Retrieval failed: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
