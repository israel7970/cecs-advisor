from pathlib import Path
import pytest

from src.router import UnifiedAdvisorRouter
from src.schedule_loader import load_term_schedule, synthesize_schedule


def test_zero_overlap_on_real_fall_schedule():
    sched_path = Path("data/schedules/term_2027_fall.json")
    if not sched_path.exists():
        pytest.skip("term_2027_fall.json not found.")
    sched = load_term_schedule(sched_path)
    sol = synthesize_schedule(
        schedule=sched,
        target_courses=["COMP 110", "COMP 122", "COMP 182", "COMP 222", "COMP 256"],
        max_units=15.0,
    )
    assert sol.has_any_time_overlap() is False
    assert sol.total_units <= 15.0


def test_router_enforces_ferpa_opt_out():
    students_path = Path("data/students.json")
    catalog_path = Path("data/csun_catalog.json")
    if not (students_path.exists() and catalog_path.exists()):
        pytest.skip("Required data files missing.")

    router = UnifiedAdvisorRouter()
    opted_out = next(
        (s for s in router.advisory_engine.student_dataset.students if not s.allows_profile_sharing),
        None,
    )
    assert opted_out is not None

    resp = router.route(
        query="What courses should I take next?",
        student_id=opted_out.student_id,
        force_privacy_opt_out=True,
        use_llm=False,
    )
    assert resp.privacy_mode == "ferpa_opt_out_fallback"
    assert resp.used_personal_data is False
