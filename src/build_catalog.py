"""Assemble unified data/csun_catalog.json from parsed courses and programs."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

LOGGER = logging.getLogger(__name__)


class UnifiedCatalog(BaseModel):
    """Combined catalog courses and degree program requirements."""

    model_config = ConfigDict(extra="forbid")

    catalog_year: str = "2026-2027"
    courses: list[dict[str, Any]] = Field(default_factory=list)
    programs: list[dict[str, Any]] = Field(default_factory=list)


def _extract_list(payload: Any, key: str) -> list[dict[str, Any]]:
    """Extract a list of dicts from either a top-level list or a keyed dict."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict) and isinstance(payload.get(key), list):
        return [item for item in payload[key] if isinstance(item, dict)]
    raise ValueError(f"Expected list or dict containing '{key}'.")


def build_unified_catalog(
    courses_path: Path, programs_path: Path, catalog_year: str = "2026-2027"
) -> UnifiedCatalog:
    """Load parsed courses and program requirements into a unified catalog model."""
    if not courses_path.exists():
        raise FileNotFoundError(f"Missing parsed courses file: {courses_path}")
    if not programs_path.exists():
        raise FileNotFoundError(f"Missing parsed programs file: {programs_path}")

    courses_raw = json.loads(courses_path.read_text(encoding="utf-8"))
    programs_raw = json.loads(programs_path.read_text(encoding="utf-8"))

    courses = _extract_list(courses_raw, "courses")
    programs = _extract_list(programs_raw, "programs")

    if not courses:
        raise ValueError("No parsed courses found.")
    if not programs:
        raise ValueError("No parsed programs found.")

    return UnifiedCatalog(
        catalog_year=catalog_year,
        courses=courses,
        programs=programs,
    )


def main() -> None:
    """CLI entrypoint to write unified data/csun_catalog.json."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description="Build unified data/csun_catalog.json.")
    parser.add_argument(
        "--courses", type=Path, default=Path("data/catalog_courses.json")
    )
    parser.add_argument(
        "--programs", type=Path, default=Path("data/program_requirements.json")
    )
    parser.add_argument("--output", type=Path, default=Path("data/csun_catalog.json"))
    parser.add_argument("--catalog-year", type=str, default="2026-2027")
    args = parser.parse_args()

    try:
        unified = build_unified_catalog(
            courses_path=args.courses,
            programs_path=args.programs,
            catalog_year=args.catalog_year,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(unified.model_dump_json(indent=2), encoding="utf-8")
        LOGGER.info(
            "Wrote unified catalog (%d courses, %d programs) to %s",
            len(unified.courses),
            len(unified.programs),
            args.output,
        )
    except (OSError, FileNotFoundError, ValidationError, ValueError, json.JSONDecodeError) as exc:
        LOGGER.error("Failed building unified catalog: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
