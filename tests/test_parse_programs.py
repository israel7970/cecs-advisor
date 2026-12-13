import pytest

from src.parse_programs import PROGRAM_FILES, parse_all_programs, parse_program_html


SAMPLE_PROGRAM_HTML = """
<html><body>
<h1>B.S. in Sample Computing</h1>
<h2>Program Requirements</h2>
<p>Requires 120 units.</p>
<h3>Special Grade Requirements</h3>
<p>Transfer courses require a C. CSUN courses require a C-.</p>
<h3>1. Lower Division Required Courses (6 units)</h3>
<p>COMP 110/L Intro (3/1)<br />or COMP 111A/L and COMP 111B/L Intro Part A and B (2/1, 2/1)</p>
<h4>Total Units in the Major: 80</h4>
<h4>General Education Units: 30</h4>
<h4>Total Units Required for the B.S. Degree: 120</h4>
</body></html>
"""


def test_parse_sample_program_alternatives():
    parsed = parse_program_html(SAMPLE_PROGRAM_HTML, "bs_sample")
    assert parsed.program_title == "B.S. in Sample Computing"
    assert parsed.sections[0].stated_units == "6"
    assert parsed.sections[0].course_groups[0].alternatives == [
        ["COMP 110/L"],
        ["COMP 111A/L", "COMP 111B/L"],
    ]
    assert parsed.summary_totals["Total Units Required for the B.S. Degree"] == "120"
    assert parsed.unparsed_lines == []


def test_real_cached_programs_when_available():
    if not all(p.exists() for p in PROGRAM_FILES.values()):
        pytest.skip("Cached program HTML files not found.")
    out = parse_all_programs(PROGRAM_FILES)
    assert len(out.programs) == 2
    cs = next(p for p in out.programs if p.program_key == "bs_computer_science")
    cit = next(
        p for p in out.programs if p.program_key == "bs_computer_information_technology"
    )
    assert cs.summary_totals["General Education Units"] == "27"
    assert cit.summary_totals["General Education Units"] == "34"
