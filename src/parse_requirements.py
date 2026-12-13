"""Turn catalog requirement sentences into structured prerequisite rules.

Input : data/catalog_courses.json (written by parse_catalog)
Output: data/catalog_requirements.json plus a review report.

Principle: never guess. A clause is converted only when every word of it is
understood. Anything else is kept verbatim and marked 'unparsed', so the
schedule solver can treat it as "cannot verify" instead of silently passing.

Run from the project root:
    python -m src.parse_requirements
"""

import argparse
import logging
import re
from collections import Counter
from pathlib import Path

from src.catalog_schema import CatalogCourse, CatalogData
from src.generate_students import ROOT
from src.requirements_schema import CourseRequirements, RequirementClause, RequirementsData
from src.schemas import GRADE_POINTS

logger = logging.getLogger(__name__)

CATALOG_JSON = ROOT / "data" / "catalog_courses.json"
DEFAULT_OUTPUT = ROOT / "data" / "catalog_requirements.json"
MAX_ALTERNATIVES = 24

QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"})

COURSE_ID = re.compile(r"\b[A-Z]{2,4} \d{3}[A-Z]{0,2}(?:/L)?\b")
LABEL = re.compile(
    r"(Pre/Corequisites?|Prerequisites?|Corequisites?|Recommended Preparatory|Recommended Preparation)\s*:"
)
CONDITIONAL = re.compile(
    r"\bFor [^.:;]{2,80}?,\s*(?=(?:Pre/Corequisites?|Prerequisites?|Corequisites?)\s*:)"
)
GRADE_PREFIX = re.compile(r'(?:Grades?\s+of\s+)?"?(?P<grade>[A-D][+-]?)"?\s+or\s+better\s+in\b')
GRADE_SUFFIX = re.compile(r'\s*with\s+a\s+grade\s+of\s+"?(?P<grade>[A-D][+-]?)"?\s+or\s+better')
OR_EQUIVALENT = re.compile(r"\bor\s+equivalent\b", re.IGNORECASE)
FILLER = re.compile(
    r"\b(?:completion|completed|of|in|each|either|any|one|all|both|and|or)\b", re.IGNORECASE
)
TOKEN = re.compile(
    r"(?P<id>\b[A-Z]{2,4} \d{3}[A-Z]{0,2}(?:/L)?\b)|(?P<and>\band\b)|(?P<or>\bor\b)"
    r"|(?P<lp>\()|(?P<rp>\))|(?P<comma>,)"
)

NON_COURSE_PATTERNS = {
    "writing_requirement": re.compile(r"\bwriting (?:requirement|proficiency)\b", re.IGNORECASE),
    "ge_requirement": re.compile(r"\bGE\b"),
    "consent": re.compile(r"\b(?:consent|permission|approval)\b", re.IGNORECASE),
    "standing": re.compile(r"\bstanding\b", re.IGNORECASE),
    "admission": re.compile(r"\b(?:admission|admitted)\b", re.IGNORECASE),
    "placement": re.compile(r"\bplacement\b", re.IGNORECASE),
}


class ClauseError(ValueError):
    """Raised when a clause's and/or structure cannot be read unambiguously."""


def tokenize(text: str) -> list[tuple[str, str]]:
    """Reduce a clause to course ids, and/or, parentheses and commas."""
    return [(match.lastgroup, match.group()) for match in TOKEN.finditer(text)]


def leftover_words(text: str) -> str:
    """Words left over once course ids and connecting filler words are removed.

    If anything is left, the clause says something beyond a plain course rule
    (a placement exam, an admission condition, a note...) and we must not
    pretend to understand it.
    """
    without_ids = COURSE_ID.sub(" ", text)
    without_filler = FILLER.sub(" ", without_ids)
    return " ".join(re.sub(r"[,.;:()]", " ", without_filler).split())


def default_comma_op(text: str) -> str | None:
    """'each of' makes bare commas mean 'and'; 'any of'/'one of'/'either' mean 'or'."""
    wants_and = re.search(r"\b(?:each|all|both)\b", text, re.IGNORECASE)
    wants_or = re.search(r"\b(?:any|one|either)\b", text, re.IGNORECASE)
    if wants_and and not wants_or:
        return "and"
    if wants_or and not wants_and:
        return "or"
    return None


def resolve_commas(
    tokens: list[tuple[str, str]], default_op: str | None
) -> tuple[list[tuple[str, str]], list[str]]:
    """Replace each bare comma by 'and' or 'or'. Returns (tokens, assumptions)."""
    assumptions: list[str] = []
    cleaned = []
    for index, token in enumerate(tokens):
        if token[0] == "comma" and index + 1 < len(tokens) and tokens[index + 1][0] in ("and", "or"):
            continue
        cleaned.append(token)

    resolved: list[tuple[str, str]] = []
    for index, token in enumerate(cleaned):
        if token[0] != "comma":
            resolved.append(token)
            continue
        before = cleaned[index - 1][0] if index > 0 else None
        after = cleaned[index + 1][0] if index + 1 < len(cleaned) else None
        if (before, after) != ("id", "id"):
            raise ClauseError("a comma next to a parenthesis or at the edge of the clause")
        op = default_op
        if op is None:
            op = next((t[0] for t in cleaned[index + 1:] if t[0] in ("and", "or")), None)
        if op is None:
            op = "and"
            note = "comma-separated list with no 'and' or 'or' read as 'and'"
            if note not in assumptions:
                assumptions.append(note)
        resolved.append((op, op))
    return resolved, assumptions


def to_dnf(tokens: list[tuple[str, str]]) -> list[list[str]]:
    """Parse an and/or/parentheses expression into an OR of AND-groups.

    Precedence: parentheses, then 'and', then 'or'.
    """
    position = 0

    def peek() -> str | None:
        return tokens[position][0] if position < len(tokens) else None

    def parse_or() -> list[list[str]]:
        nonlocal position
        groups = parse_and()
        while peek() == "or":
            position += 1
            groups = groups + parse_and()
        return groups

    def parse_and() -> list[list[str]]:
        nonlocal position
        groups = parse_atom()
        while peek() == "and":
            position += 1
            right = parse_atom()
            groups = [left + [c for c in extra if c not in left] for left in groups for extra in right]
        return groups

    def parse_atom() -> list[list[str]]:
        nonlocal position
        kind = peek()
        if kind == "id":
            value = tokens[position][1]
            position += 1
            return [[value]]
        if kind == "lp":
            position += 1
            groups = parse_or()
            if peek() != "rp":
                raise ClauseError("missing closing parenthesis")
            position += 1
            return groups
        raise ClauseError("expected a course id or '('")

    groups = parse_or()
    if position != len(tokens):
        raise ClauseError("unexpected words or two course ids with no 'and'/'or' between them")

    unique: list[list[str]] = []
    for group in groups:
        if group not in unique:
            unique.append(group)
    if len(unique) > MAX_ALTERNATIVES:
        raise ClauseError(f"more than {MAX_ALTERNATIVES} alternatives")
    return unique


def parse_clause(raw: str) -> tuple[RequirementClause, list[str], list[str]]:
    """Parse one clause. Returns (clause, problems, assumptions)."""
    original = raw.strip()
    text = original.translate(QUOTES)

    def unparsed(reason: str) -> tuple[RequirementClause, list[str], list[str]]:
        return RequirementClause(text=original, kind="unparsed"), [f"'{original}': {reason}"], []

    if re.match(r"or\b", text, re.IGNORECASE):
        return unparsed("starts with 'or', so it is an alternative to the earlier clauses")
    text = re.sub(r"^and\s+", "", text)

    grade = None
    match = GRADE_PREFIX.search(text) or GRADE_SUFFIX.search(text)
    if match:
        grade = match.group("grade")
        if grade not in GRADE_POINTS or grade == "F":
            return unparsed(f"unrecognized grade {grade!r}")
        text = f"{text[:match.start()]} {text[match.end():]}"

    allows_equivalent = bool(OR_EQUIVALENT.search(text))
    text = OR_EQUIVALENT.sub(" ", text)

    if COURSE_ID.search(text):
        leftover = leftover_words(text)
        if leftover:
            return unparsed(f"also contains wording that is not a course rule: {leftover!r}")
        try:
            tokens, assumptions = resolve_commas(tokenize(text), default_comma_op(text))
            groups = to_dnf(tokens)
        except ClauseError as exc:
            return unparsed(str(exc))
        kinds = {token[0] for token in tokens}
        if "and" in kinds and "or" in kinds and "lp" not in kinds:
            assumptions.append("mixed 'and'/'or' without parentheses: 'and' read as binding tighter than 'or'")
        clause = RequirementClause(
            text=original,
            kind="courses",
            alternatives=groups,
            min_grade=grade,
            allows_equivalent=allows_equivalent,
        )
        return clause, [], [f"'{original}': {note}" for note in assumptions]

    if grade or allows_equivalent:
        return unparsed("grade or 'equivalent' wording without any course")
    matched = [name for name, pattern in NON_COURSE_PATTERNS.items() if pattern.search(text)]
    if len(matched) == 1:
        return RequirementClause(text=original, kind="non_course", non_course_type=matched[0]), [], []
    if not matched:
        return unparsed("wording not recognized")
    return unparsed(f"several kinds of condition in one clause ({', '.join(matched)})")


def parse_requirements(course: CatalogCourse) -> CourseRequirements:
    """Parse one course's requirements sentence into structured rules."""
    text = course.requirements_text.strip()
    reasons: list[str] = []
    assumptions: list[str] = []

    conditional_text = ""
    conditional = CONDITIONAL.search(text)
    if conditional:
        conditional_text = text[conditional.start():].strip()
        text = text[:conditional.start()].strip()
        reasons.append(f"rule for a subgroup ({conditional_text!r}) cannot be represented")

    parts = LABEL.split(text)
    other_text = parts[0].strip()
    if other_text:
        reasons.append(f"text before the first label: {other_text!r}")

    prerequisites: list[RequirementClause] = []
    corequisites: list[RequirementClause] = []
    pre_or_corequisites: list[RequirementClause] = []
    recommended: list[str] = []
    for label, body in zip(parts[1::2], parts[2::2]):
        body = body.strip().rstrip(".").strip()
        if label.startswith("Recommended"):
            recommended.append(f"{label}: {body}")
            continue
        if label.startswith("Pre/"):
            target = pre_or_corequisites
        elif label.startswith("Coreq"):
            target = corequisites
        else:
            target = prerequisites
        for piece in body.split(";"):
            if not piece.strip():
                continue
            clause, problems, notes = parse_clause(piece)
            target.append(clause)
            reasons.extend(problems)
            assumptions.extend(notes)

    if reasons:
        status = "unparsed"
    elif assumptions:
        status = "assumed"
    else:
        status = "parsed"
    return CourseRequirements(
        course_id=course.course_id,
        requirements_text=course.requirements_text,
        prerequisites=prerequisites,
        corequisites=corequisites,
        pre_or_corequisites=pre_or_corequisites,
        recommended_text=" ".join(recommended),
        conditional_text=conditional_text,
        other_text=other_text,
        status=status,
        review_reasons=reasons + assumptions,
    )


def course_ids_found(requirements: CourseRequirements) -> set[str]:
    """Every course id the parse accounts for, structured or kept as raw text."""
    found: set[str] = set()
    for clause in requirements.prerequisites + requirements.corequisites + requirements.pre_or_corequisites:
        for group in clause.alternatives:
            found.update(group)
        if clause.kind == "unparsed":
            found.update(COURSE_ID.findall(clause.text))
    for raw in (requirements.recommended_text, requirements.conditional_text, requirements.other_text):
        found.update(COURSE_ID.findall(raw))
    return found


def check_references(course: CatalogCourse, requirements: CourseRequirements) -> list[str]:
    """Every course the catalog page hyperlinks must be accounted for in the parse."""
    found = course_ids_found(requirements)
    return [
        f"{course.course_id}: linked course {linked} is not accounted for in the parsed rules"
        for linked in course.referenced_courses
        if linked not in found
    ]


def parse_all(courses: list[CatalogCourse]) -> tuple[list[CourseRequirements], list[str]]:
    """Parse every course; returns (results, cross-check problems)."""
    results: list[CourseRequirements] = []
    problems: list[str] = []
    for course in courses:
        requirements = parse_requirements(course)
        results.append(requirements)
        problems.extend(check_references(course, requirements))
    return results, problems


def format_report(results: list[CourseRequirements], problems: list[str]) -> list[str]:
    """Human-readable review report."""
    counts = Counter(item.status for item in results)
    lines = [f"Courses: {len(results)} | status counts: {dict(counts)}"]
    for status in ("assumed", "unparsed"):
        flagged = [item for item in results if item.status == status]
        if not flagged:
            continue
        lines.append("")
        lines.append(f"--- {status.upper()} ({len(flagged)}): a human should read these ---")
        for item in flagged:
            lines.append(f"{item.course_id}: {item.requirements_text}")
            for reason in item.review_reasons:
                lines.append(f"    * {reason}")
    lines.append("")
    lines.append(f"Cross-check problems (linked course missing from the parse): {len(problems)}")
    lines.extend(f"    ! {problem}" for problem in problems)
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse catalog requirement sentences into rules")
    parser.add_argument("--catalog", type=Path, default=CATALOG_JSON)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--show", action="append", help='print one parsed course, e.g. --show "COMP 322/L"')
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        catalog = CatalogData.model_validate_json(args.catalog.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"{args.catalog} not found. Run: python -m src.parse_catalog") from None

    results, problems = parse_all(catalog.courses)
    for line in format_report(results, problems):
        print(line)

    data = RequirementsData(catalog_year=catalog.catalog_year, items=results)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(data.model_dump_json(indent=2), encoding="utf-8")
    logger.info("Wrote %d courses to %s", len(results), args.output)

    by_id = {item.course_id: item for item in results}
    for wanted in args.show or []:
        item = by_id.get(wanted)
        if item is None:
            logger.error("No parsed course with id %r", wanted)
        else:
            print(item.model_dump_json(indent=2))

    if problems:
        raise SystemExit(f"{len(problems)} cross-check problems; see the report above.")


if __name__ == "__main__":
    main()
