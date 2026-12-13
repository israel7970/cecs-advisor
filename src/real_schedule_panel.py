"""Streamlit pieces for the real class-search schedule builder."""

import json
import re
import tempfile
from pathlib import Path

from src.import_schedule import build_term, summarize
from src.real_solver import Preferences, available_terms, base_id, describe, load_term, solve, term_path

CODE = re.compile(r"\b(COMP|CIT)\s?(\d{3})", re.IGNORECASE)
TIMES = {"No limit": None, "8:00 AM": 480, "9:00 AM": 540, "10:00 AM": 600, "11:00 AM": 660}
END_TIMES = {"No limit": None, "3:00 PM": 900, "5:00 PM": 1020, "7:00 PM": 1140}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


NOT_PASSING = {"F", "W", "WU", "NC", "I", "IC", "D", "D+", "D-", "U"}


def completed_courses(student_id: str | None, path: Path = Path("data/students.json")) -> set[str] | None:
    """Passing course ids from a student's transcript, or None when no student is selected."""
    if not student_id:
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    students = raw.get("students", raw) if isinstance(raw, dict) else raw
    for student in students:
        if isinstance(student, dict) and student.get("student_id") == student_id:
            for value in student.values():
                if isinstance(value, list) and value and isinstance(value[0], dict) and "course_id" in value[0]:
                    return {c["course_id"] for c in value if str(c.get("grade", "")).upper() not in NOT_PASSING}
            return set()
    return None


def real_terms() -> list[str]:
    return available_terms()


def result_rows(result) -> list[dict]:
    rows = []
    for bundle in result.bundles:
        for s in bundle.sections:
            when = ", ".join(
                f"{''.join(d[:2] for d in m.days)} {m.start_minute // 60:02d}:{m.start_minute % 60:02d}-{m.end_minute // 60:02d}:{m.end_minute % 60:02d}"
                for m in s.meetings) or "Asynchronous (time arranged)"
            rows.append({"Course": s.course_id, "Section": s.section_number, "Class #": s.class_number, "Units": s.units,
                         "When": when, "Instructor": "Staff (not yet released)" if s.instructor_is_staff else s.instructor,
                         "Room": s.location, "Seats open": s.seats_available})
    return rows


def try_chat_schedule(prompt: str, term: str, completed: set[str] | None = None, opted_out: bool = False,
                      max_units: float | None = None) -> str | None:
    """Answer a chat schedule request from real data, or None when no course codes are named."""
    codes = list(dict.fromkeys(f"{s.upper()} {n}" for s, n in CODE.findall(prompt)))
    prefs = parse_chat_prefs(prompt)
    if not codes:
        return ("To build a schedule from the real class search, name the courses, for example: "
                "\"Build me a schedule with COMP 182, COMP 282 and COMP 322\". "
                "You can also use the Real Schedule Builder panel above the chat.")
    data = load_term(term) if term and " " in term else None
    if data is None:
        known = ", ".join(real_terms()) or "none yet"
        return f"No class-search schedule has been imported for {term}. Imported terms: {known}. Use the Import a term box to add it."
    reply = describe(solve(data, codes, prefs, completed=completed, max_units=max_units))
    notice = prereq_notice(completed, opted_out)
    return reply + ("\n\n" + notice if notice else "")


def render_real_schedule_panel(st, term: str, completed: set[str] | None = None, opted_out: bool = False,
                               max_units: float | None = None) -> None:
    with st.expander("Real Schedule Builder (CSUN class search data)", expanded=False):
        data = load_term(term) if term and " " in term else None
        if data is None:
            st.info(f"No class-search schedule imported for {term}. Use 'Import a term' below.")
        else:
            offered = sorted({s.course_id for s in data.sections if s.component != "LAB" and s.component != "SUP"})
            chosen = st.multiselect(f"Courses to take in {data.term}", offered, key="rs_courses")
            c1, c2, c3 = st.columns(3)
            avoid = c1.multiselect("Avoid days", DAYS, key="rs_avoid")
            early = c2.selectbox("Earliest start", list(TIMES), key="rs_early")
            late = c3.selectbox("Latest end", list(END_TIMES), key="rs_late")
            closed = st.checkbox("Include closed/full sections", key="rs_closed")
            if st.button("Build schedule", key="rs_build") and chosen:
                prefs = Preferences(tuple(avoid), TIMES[early], END_TIMES[late], closed)
                result = solve(data, chosen, prefs, completed=completed, max_units=max_units)
                st.dataframe(result_rows(result), use_container_width=True)
                st.caption(f"{result.total_units:g} units. Verified: no two meetings overlap. 'Staff' means the department has not released the instructor. Asynchronous sections have no fixed time.")
                for course, why in result.unscheduled.items():
                    st.warning(f"Could not schedule {course}: {why}")
                notice = prereq_notice(completed, opted_out)
                if notice:
                    st.warning(notice)
        st.markdown("**Import a term**")
        new_term = st.text_input("Term name (for example Fall 2027)", key="rs_term")
        text = st.text_area("Paste the copied class search text (sections expanded)", height=150, key="rs_text")
        if st.button("Import term", key="rs_import"):
            if not new_term or not text.strip():
                st.error("Enter a term name and paste the text first.")
            else:
                with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tmp:
                    tmp.write(text)
                imported, problems = build_term(new_term.strip(), [Path(tmp.name)]) if re.match(r"^(Fall|Spring|Summer|Winter) \d{4}$", new_term.strip()) else (None, ["Term must look like Fall 2027."])
                if imported is None:
                    st.error("Nothing imported:\n" + "\n".join(problems[:10]))
                else:
                    path = term_path(imported.term)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(json.loads(imported.model_dump_json()), indent=1), encoding="utf-8")
                    st.success("Imported. Reload the page to pick it from the Target Term list.\n\n" + "  \n".join(summarize(imported)))


GRADE = re.compile(r"(?<![A-Za-z0-9+\-])(IP|A-|A|B\+|B-|B|C\+|C-|C|D\+|D-|D|F|CR|W|WU|NC|IC|I)(?![A-Za-z0-9+\-])")
COURSE = re.compile(r"\b([A-Z]{2,4})\s?(\d{3}[A-Z]?)(?:/L)?\b")
DAY_WORDS = {"monday": "Mon", "tuesday": "Tue", "wednesday": "Wed", "thursday": "Thu", "friday": "Fri", "saturday": "Sat", "sunday": "Sun"}


def parse_transcript(text: str) -> tuple[set[str], list[str]]:
    """Read pasted transcript text. Returns (passed course ids, course ids skipped as not passed)."""
    lines = [line for line in text.upper().splitlines() if COURSE.search(line)]
    any_grade = any(GRADE.search(COURSE.sub(" ", line)) for line in lines)
    passed: set[str] = set()
    skipped: list[str] = []
    for line in lines:
        grades = GRADE.findall(COURSE.sub(" ", line))
        for subject, number in COURSE.findall(line):
            course = f"{subject} {number}"
            if not any_grade or (grades and grades[-1] not in NOT_PASSING):
                passed.add(course)
            elif course not in skipped:
                skipped.append(course)
    return passed, skipped


def parse_transcript_full(text: str) -> tuple[set[str], list[str], set[str]]:
    """Like parse_transcript, but also returns courses marked IP (in progress), which count as passed."""
    passed, skipped = parse_transcript(text)
    ip: set[str] = set()
    for line in text.upper().splitlines():
        grades = GRADE.findall(COURSE.sub(" ", line))
        if grades and grades[-1] == "IP":
            ip.update(f"{s} {n}" for s, n in COURSE.findall(line))
    return passed, skipped, ip


def render_transcript_box(st) -> set[str] | None:
    """Sidebar box where the student pastes or uploads their own transcript."""
    st.subheader("Your transcript")
    st.caption("Paste your completed courses with grades, one per line (for example: COMP 110 A). Nothing is stored.")
    text = st.text_area("Paste transcript", height=140, key="user_transcript")
    upload = st.file_uploader("...or upload a .txt or .pdf transcript", type=["txt", "pdf"], key="user_transcript_file")
    if upload is not None:
        try:
            if upload.name.lower().endswith(".pdf"):
                from pypdf import PdfReader
                text += "\n" + "\n".join((page.extract_text() or "") for page in PdfReader(upload).pages)
            else:
                text += "\n" + upload.getvalue().decode("utf-8", errors="ignore")
        except Exception as exc:
            st.error(f"Could not read that file ({exc}). Paste the text instead.")
    if not text.strip():
        st.session_state["ip_courses"] = []
        return None
    passed, skipped, ip = parse_transcript_full(text)
    st.session_state["ip_courses"] = sorted(ip)
    if ip:
        st.info("In progress (IP) courses are assumed to be passed: " + ", ".join(sorted(ip)))
    st.success(f"{len(passed)} completed courses recognized.")
    if skipped:
        st.info("Not counted as completed (no passing grade): " + ", ".join(skipped))
    return passed


def parse_chat_prefs(prompt: str) -> Preferences:
    lower = prompt.lower()
    avoid = tuple(abbr for word, abbr in DAY_WORDS.items() if re.search(rf"\b(no|avoid|not on|without|except)\s+{word}s?\b", lower))
    earliest = None
    match = re.search(r"\b(?:after|not before|starting at)\s+(\d{1,2})\s?(am|pm)\b", lower)
    if match:
        earliest = (int(match.group(1)) % 12 + (12 if match.group(2) == "pm" else 0)) * 60
    elif "no morning" in lower or "afternoon" in lower:
        earliest = 720
    latest = None
    match = re.search(r"\b(?:before|done by|end by|ending by)\s+(\d{1,2})\s?(am|pm)\b", lower)
    if match:
        latest = (int(match.group(1)) % 12 + (12 if match.group(2) == "pm" else 0)) * 60
    return Preferences(avoid_days=avoid, earliest_minute=earliest, latest_minute=latest, include_closed="include closed" in lower)


def prereq_notice(completed: set[str] | None, opted_out: bool) -> str:
    """Tell the student when prerequisites could not be checked, and why."""
    if opted_out:
        return ("Prerequisites were NOT checked. You opted out of FERPA, so I have no access to your transcript. "
                "Please verify that you meet each course's prerequisites before enrolling.")
    if completed is None:
        return ("Prerequisites were NOT checked because no transcript was provided. Paste your transcript in the "
                "sidebar to have them checked, or verify each course's prerequisites yourself.")
    return ""
