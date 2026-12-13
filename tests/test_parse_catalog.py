import pytest
from pydantic import ValidationError

from src.catalog_schema import CatalogCourse, CatalogData
from src.parse_catalog import (
    TITLE_PATTERN,
    level_band,
    parse_course_html,
    parse_directory,
    parse_units,
)

COMP_380L_HTML = """
<html><head><title>COMP 380/L. Introduction to Software Engineering and Lab (2/1)</title></head>
<body>
<h2>Course: COMP 380/L. Introduction to Software Engineering and Lab (2/1)</h2>
<div class="section-content"><p><em>Prerequisites: &#8220;C-&#8221; or better in <a href="https://catalog.csun.edu/academics/comp/courses/cit-270l/">CIT 270/L</a> or <a href="https://catalog.csun.edu/academics/comp/courses/comp-282/">COMP 282</a>; &#8220;C-&#8221; or better in <a href="https://catalog.csun.edu/academics/phil/courses/phil-230/">PHIL 230</a> or <a href="https://catalog.csun.edu/academics/ece/courses/ece-220l/">ECE 220/L</a>; and GE Basic Skills Section A1 Oral Communication. Corequisite: COMP 380L.</em> Concepts and techniques for systems engineering. Lab: 3 hours per week.</p></div>
</body></html>
"""

NO_HEADER_HTML = """
<html><body>
<h2>Course: COMP 196A-Z. Experimental Topics Courses in Computer Science (1-4)</h2>
<div class="section-content"><p>Course content to be determined.</p></div>
</body></html>
"""

URL = "https://catalog.csun.edu/academics/comp/courses/comp-380l/"


def make_course(**overrides):
    data = dict(
        course_id="COMP 110/L",
        subject="COMP",
        number=110,
        title="Introduction to Algorithms and Programming and Lab",
        units_text="3/1",
        units_kind="lecture_lab",
        lecture_units=3,
        lab_units=1,
        units_min=4,
        units_max=4,
        level_band="lower_division",
        url=URL,
        catalog_year="2026-2027",
    )
    data.update(overrides)
    return CatalogCourse(**data)


@pytest.mark.parametrize(
    "line, course_id, title, units",
    [
        ("COMP 380/L. Introduction to Software Engineering and Lab (2/1)", "COMP 380/L", "Introduction to Software Engineering and Lab", "2/1"),
        ("COMP 196A-Z. Experimental Topics Courses in Computer Science (1-4)", "COMP 196A-Z", "Experimental Topics Courses in Computer Science", "1-4"),
        ("COMP 696A,C. Directed Graduate Research (1,3)", "COMP 696A,C", "Directed Graduate Research", "1,3"),
        ("COMP 999. Programming (Python) Basics (3)", "COMP 999", "Programming (Python) Basics", "3"),
    ],
)
def test_title_pattern(line, course_id, title, units):
    match = TITLE_PATTERN.match(line)
    assert match is not None
    assert (match.group("course_id"), match.group("title"), match.group("units")) == (course_id, title, units)


@pytest.mark.parametrize(
    "text, kind, lecture, lab, low, high",
    [
        ("3", "fixed", None, None, 3, 3),
        ("3/1", "lecture_lab", 3, 1, 4, 4),
        ("1-4", "range", None, None, 1, 4),
        ("1,3", "choice", None, None, 1, 3),
        ("2-2-2", "other", None, None, None, None),
    ],
)
def test_parse_units(text, kind, lecture, lab, low, high):
    assert parse_units(text) == {
        "units_kind": kind,
        "lecture_units": lecture,
        "lab_units": lab,
        "units_min": low,
        "units_max": high,
    }


@pytest.mark.parametrize(
    "number, band",
    [(110, "lower_division"), (299, "lower_division"), (300, "upper_division"),
     (499, "upper_division"), (500, "level_500"), (599, "level_500"), (600, "level_600")],
)
def test_level_band_boundaries(number, band):
    assert level_band(number) == band


def test_parse_full_course_page():
    course, notes = parse_course_html(COMP_380L_HTML, URL)
    assert course.course_id == "COMP 380/L"
    assert course.units_kind == "lecture_lab"
    assert (course.lecture_units, course.lab_units, course.units_min) == (2, 1, 3)
    assert course.level_band == "upper_division"
    assert course.requirements_text.startswith("Prerequisites:")
    assert course.requirements_text.endswith("Corequisite: COMP 380L.")
    assert "\u201cC-\u201d or better in CIT 270/L or COMP 282;" in course.requirements_text
    assert course.referenced_courses == ["CIT 270/L", "COMP 282", "PHIL 230", "ECE 220/L"]
    assert course.description.startswith("Concepts and techniques")
    assert "Prerequisites" not in course.description
    assert notes == []


def test_parse_course_without_requirements():
    course, notes = parse_course_html(NO_HEADER_HTML, URL)
    assert course.course_id == "COMP 196A-Z"
    assert course.units_kind == "range"
    assert course.requirements_text == ""
    assert course.referenced_courses == []
    assert course.description == "Course content to be determined."
    assert notes == []


def test_directory_reports_bad_pages_without_stopping(tmp_path):
    (tmp_path / "comp-380l.html").write_text(COMP_380L_HTML, encoding="utf-8")
    (tmp_path / "comp-bad.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "_listing.html").write_text("<html>ignored</html>", encoding="utf-8")
    courses, issues = parse_directory(tmp_path)
    assert [c.course_id for c in courses] == ["COMP 380/L"]
    assert any("comp-bad.html" in issue and "FAILED" in issue for issue in issues)


def test_inverted_unit_range_rejected():
    with pytest.raises(ValidationError):
        make_course(units_kind="range", lecture_units=None, lab_units=None, units_min=4, units_max=1)


def test_lecture_lab_requires_both_parts():
    with pytest.raises(ValidationError):
        make_course(lab_units=None)


def test_subject_must_match_course_id():
    with pytest.raises(ValidationError):
        make_course(subject="CIT")


def test_duplicate_course_ids_rejected():
    with pytest.raises(ValidationError):
        CatalogData(catalog_year="2026-2027", source_url="https://example.org", courses=[make_course(), make_course()])


TWO_CONTAINERS_HTML = """
<html><body>
<h2>Course: COMP 380/L. Introduction to Software Engineering and Lab (2/1)</h2>
<div class="section-content"><h3>Computer Science</h3></div>
<div class="section-content"><p><em>Prerequisites: COMP 282. Corequisite: COMP 380L.</em> Concepts and techniques.</p></div>
</body></html>
"""

NO_CONTAINER_HTML = """
<html><body>
<h2>Course: COMP 282. Advanced Data Structures (3)</h2>
<div><p><em>Prerequisites: COMP 182/L.</em> Advanced structures.</p></div>
</body></html>
"""


def test_text_found_when_an_earlier_empty_container_exists():
    course, notes = parse_course_html(TWO_CONTAINERS_HTML, URL)
    assert course.requirements_text == "Prerequisites: COMP 282. Corequisite: COMP 380L."
    assert course.description == "Concepts and techniques."
    assert notes == []


def test_falls_back_to_the_italic_paragraph_without_a_container():
    course, notes = parse_course_html(NO_CONTAINER_HTML, URL)
    assert course.requirements_text == "Prerequisites: COMP 182/L."
    assert course.description == "Advanced structures."


def test_real_cache_has_descriptions_when_present():
    from src.scrape_catalog import RAW_DIR

    if not RAW_DIR.exists():
        pytest.skip("no cached catalog on this machine")
    courses, _ = parse_directory(RAW_DIR)
    with_text = sum(1 for c in courses if c.description)
    assert with_text >= 0.9 * len(courses)
