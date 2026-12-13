from pathlib import Path
import pytest

from src.retriever import HybridCatalogRetriever, build_catalog_chunks, reciprocal_rank_fusion


def test_reciprocal_rank_fusion_ordering():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "a", "d"]], k=60)
    assert fused["a"] == fused["b"]
    assert fused["a"] > fused["c"]
    assert fused["a"] > fused["d"]


def test_hybrid_retriever_on_catalog():
    catalog_file = Path("data/csun_catalog.json")
    if not catalog_file.exists():
        pytest.skip("csun_catalog.json not found.")

    chunks = build_catalog_chunks(catalog_file)
    assert len(chunks) > 90

    retriever = HybridCatalogRetriever(
        catalog_path=catalog_file,
        persist_dir=Path("data/test_chroma_db"),
        collection_name="test_csun_catalog",
    )
    hits = retriever.retrieve("COMP 380/L prerequisites and software engineering", top_k=3)
    assert len(hits) == 3
    assert any("380" in h.title for h in hits)
