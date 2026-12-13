import json
from pathlib import Path
import pytest

from src.build_catalog import build_unified_catalog


def test_build_unified_catalog_from_real_data():
    courses_file = Path("data/catalog_courses.json")
    programs_file = Path("data/program_requirements.json")
    if not (courses_file.exists() and programs_file.exists()):
        pytest.skip("Parsed catalog/program files not yet present.")

    unified = build_unified_catalog(courses_file, programs_file)
    assert len(unified.courses) >= 80
    assert len(unified.programs) == 2

    out_path = Path("data/csun_catalog.json")
    out_path.write_text(unified.model_dump_json(indent=2), encoding="utf-8")
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert len(loaded["courses"]) == len(unified.courses)
    assert len(loaded["programs"]) == 2
