"""Answer 'what does Professor X teach' and 'who teaches COMP NNN' from the imported class-search data."""

import re

from src.mdfmt import md_lines
from src.real_solver import available_terms, base_id, load_term

TERM_IN_TEXT = re.compile(r"\b(Fall|Spring|Summer|Winter)\s+(\d{4})\b", re.I)
CODE = re.compile(r"\b(COMP|CIT)\s?(\d{3})", re.I)
NAME_PATTERNS = [
    re.compile(r"(?:what|which)\s+(?:classes|courses|sections)\s+(?:does|is|will)\s+(?:professor\s+|prof\.?\s+|dr\.?\s+)?(.+?)\s+(?:teach|teaching)\b", re.I),
    re.compile(r"(?:does|is|will)\s+(?:professor\s+|prof\.?\s+|dr\.?\s+)?(.+?)\s+(?:teach|teaching)\b", re.I),
    re.compile(r"(?:taught by|classes (?:of|by)|courses (?:of|by)|sections (?:of|by))\s+(?:professor\s+|prof\.?\s+|dr\.?\s+)?(.+?)(?:\s+(?:this|in|for|during|next)\b|[?.!,]|$)", re.I),
    re.compile(r"(?:professor|prof\.?|dr\.?)\s+([A-Za-z.'-]+(?:\s+[A-Za-z.'-]+)?)\s+(?:teach|teaches|teaching)\b", re.I),
    re.compile(r"([A-Za-z.'-]+(?:\s+[A-Za-z.'-]+)+?)'s\s+(?:classes|courses|sections)\b", re.I),
]
WHO_TEACHES = re.compile(r"\bwho\s+(?:is\s+)?(?:teach|teaches|teaching)|\btaught by whom|\binstructors?\s+(?:for|of)\b|\bprofessors?\s+(?:for|of)\b", re.I)
TITLES = {"professor", "prof", "dr", "mr", "ms", "mrs"}
DEMONSTRATIVE = {"this", "semester", "term", "the", "next", "fall", "spring", "summer", "winter"}


def extract_name(prompt: str) -> str | None:
    for pattern in NAME_PATTERNS:
        match = pattern.search(prompt)
        if match:
            name = re.sub(r"\b(this|next)\s+(semester|term)\b.*$", "", match.group(1), flags=re.I).strip(" .,?!")
            tokens = [t for t in re.findall(r"[A-Za-z'-]+", name) if t.lower() not in TITLES | DEMONSTRATIVE]
            if tokens:
                return " ".join(tokens)
    return None


def is_professor_request(prompt: str) -> bool:
    if CODE.search(prompt) and WHO_TEACHES.search(prompt):
        return True
    return extract_name(prompt) is not None and bool(re.search(r"\b(teach\w*|taught|classes|courses|sections)\b", prompt, re.I))


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in re.findall(r"[A-Za-z'-]{2,}", text)}


def _when(section) -> str:
    if section.time_arranged:
        return "Asynchronous (time arranged)"
    m = section.meetings[0]
    days = "".join(d[:2] for d in m.days)
    return f"{days} {m.start_minute // 60:02d}:{m.start_minute % 60:02d}-{m.end_minute // 60:02d}:{m.end_minute % 60:02d}"


def _line(section) -> str:
    return (f"- {section.course_id} {section.title_abbrev} ({section.component}) sec {section.section_number} | class# {section.class_number} | "
            f"{_when(section)} | {section.location} | {section.online_type or 'In person'} | {section.seats_available} seats ({section.status})")


def _term(prompt: str, term: str) -> str:
    match = TERM_IN_TEXT.search(prompt)
    return f"{match.group(1).title()} {match.group(2)}" if match else term


def professor_answer(prompt: str, term: str, term_dir=None) -> str:
    term = _term(prompt, term)
    data = load_term(term, term_dir) if term_dir else (load_term(term) if term and " " in term else None)
    if data is None:
        known = ", ".join(available_terms()) or "none yet"
        return f"No class-search schedule has been imported for {term}. Imported terms: {known}."
    if CODE.search(prompt) and WHO_TEACHES.search(prompt):
        lines = []
        for subject, number in dict.fromkeys(CODE.findall(prompt.upper())):
            course = f"{subject} {number}"
            sections = [s for s in data.sections if base_id(s.course_id) == course]
            if not sections:
                lines.append(f"{course} is not offered in {term} in the class-search data I have.")
                continue
            lines.append(f"Instructors for {course} in {term}:")
            for s in sections:
                who = "Staff (the department hasn't released the instructor yet)" if s.instructor_is_staff else s.instructor.replace(",", ", ")
                lines.append(f"- {s.course_id} sec {s.section_number} ({s.component}) | {who} | {_when(s)}")
        return md_lines(lines)
    name = extract_name(prompt) or ""
    wanted = _tokens(name)
    people: dict[str, list] = {}
    for s in data.sections:
        if not s.instructor_is_staff and wanted and wanted <= _tokens(s.instructor):
            people.setdefault(s.instructor, []).append(s)
    if not people:
        return md_lines([
            f"I couldn't find an instructor matching \"{name}\" in the {term} class-search data (COMP and CIT sections only).",
            "Check the spelling, or the instructor may not teach COMP/CIT courses that term, or the department hasn't released the name yet (shown as Staff).",
        ])
    lines = []
    if len(people) > 1:
        lines.append(f"More than one instructor matches \"{name}\": " + "; ".join(i.replace(",", ", ") for i in people) + ". Showing all of them.")
    for instructor, sections in people.items():
        order = sorted(sections, key=lambda s: (s.course_id, s.section_number))
        lines.append(f"{instructor.replace(',', ', ')} teaches {len(order)} sections in {term}:")
        lines += [_line(s) for s in order]
    lines.append("Source: CSUN class search data you imported; instructor names appear as the department released them.")
    return md_lines(lines)
