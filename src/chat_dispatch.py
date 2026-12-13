"""Routes a chat prompt to a deterministic answer module, or None to fall through to the language model."""

import re

from src.complement import complement_answer, is_complement_request
from src.domain_emphasis import domain_answer, is_domain_request
from src.elective_tracks import recommend_for_track
from src.ge import ge_answer
from src.professor import is_professor_request, professor_answer
from src.guardrails import off_topic_message
from src.real_schedule_panel import try_chat_schedule
from src.research import answer_research, is_research_request

SCHEDULE_WORDS = re.compile(r"\b(schedule|timetable|class times?|sections?)\b", re.IGNORECASE)


def dispatch(prompt: str, term: str, completed: set[str] | None, major: str | None, opted_out: bool,
             is_schedule=None, research=answer_research, max_units: float | None = None) -> tuple[str, str] | None:
    """Return (text, kind) with kind in scope, domain, complement, research, ge, tracks, schedule; or None."""
    declined = off_topic_message(prompt)
    if declined:
        return declined, "scope"
    if is_professor_request(prompt):
        return professor_answer(prompt, term), "professor"
    if is_domain_request(prompt):
        return domain_answer(prompt, term, completed, major, max_units=max_units), "domain"
    if is_complement_request(prompt):
        return complement_answer(prompt, term, completed), "complement"
    if is_research_request(prompt):
        return research(prompt, completed, major), "research"
    reply = ge_answer(prompt, completed, major)
    if reply:
        return reply, "ge"
    reply = recommend_for_track(prompt, completed, major)
    if reply:
        return reply, "tracks"
    wants_schedule = is_schedule(prompt) if is_schedule else bool(SCHEDULE_WORDS.search(prompt))
    if wants_schedule:
        reply = try_chat_schedule(prompt, term, completed, opted_out, max_units)
        if reply is not None:
            return reply, "schedule"
    return None
