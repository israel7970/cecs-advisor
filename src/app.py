"""Streamlit web interface for the CSUN CECS Intelligent Academic Advisor."""

from __future__ import annotations

import logging

import streamlit as st

from src.advisory_engine import DEFAULT_OLLAMA_MODEL
from src.chat_dispatch import dispatch
from src.ge import ge_reminder
from src.mdfmt import schedule_markdown
from src.recommender import recommender_answer
from src.theme import apply_theme, render_hero
from src.real_schedule_panel import real_terms, render_real_schedule_panel, render_transcript_box
from src.router import UnifiedAdvisorRouter, classify_intent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

MAJORS = ["Computer Science (B.S.)", "Information Technology (B.S.)", "Other / undeclared"]


def demo_roster() -> dict:
    import json
    from pathlib import Path
    try:
        raw = json.loads(Path("data/students.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {s["student_id"]: s for s in raw.get("students", [])}


def demo_completed(profile: dict) -> set[str]:
    bad = {"F", "W", "WU", "NC", "I", "IC", "D", "D+", "D-", "U"}
    done: set[str] = set()
    for e in profile.get("transcript", []):
        if str(e.get("grade", "")).upper() not in bad:
            cid = e["course_id"]
            done.add(cid)
            done.add(cid.split("/")[0])
    return done


@st.cache_resource
def get_router(ollama_model: str) -> UnifiedAdvisorRouter:
    """Cache the router and underlying retriever across Streamlit reruns."""
    return UnifiedAdvisorRouter(ollama_model=ollama_model)


def bottleneck_answer(prompt: str):
    """Answer registration-bottleneck questions from aggregate (non-personal) trends."""
    import json
    import re
    from pathlib import Path

    if not re.search(r"bottleneck|hard(?:est)? to (?:get|enroll)|fill(?:s|ing)? up|waitlist|high demand", prompt, re.I):
        return None
    try:
        raw = json.loads(Path("data/students.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    top = sorted(raw.get("global_trends", []), key=lambda x: -x["bottleneck_score"])[:6]
    if not top:
        return None
    lines = [
        f"- **{x['course_id']}**: bottleneck score {x['bottleneck_score']:.2f}, "
        f"about {x['avg_fill_rate']:.0%} full, average waitlist {x['avg_waitlist_size']}, "
        f"average grade points {x['avg_grade_points']:.2f}"
        for x in top
    ]
    text = (
        "Likely registration bottlenecks, based on aggregate trends (no personal data used):\n\n"
        + "\n".join(lines)
        + "\n\nThese scores combine simulated demand from 500 synthetic student profiles with the real "
        "Spring 2027 section supply. Register early and keep a backup section for these courses."
    )
    return text, "info"


def major_key(label: str) -> str | None:
    if label.startswith("Computer Science"):
        return "Computer Science"
    if label.startswith("Information Technology"):
        return "Information Technology"
    return None


def main() -> None:
    """Render the CSUN CECS Advisory & Schedule Optimization Streamlit UI."""
    st.set_page_config(page_title="CSUN CECS Advisor & Schedule Builder", page_icon="🎓", layout="wide")
    apply_theme(st)
    render_hero(st)

    with st.sidebar:
        st.header("Session & Privacy Controls")
        ferpa_opt_out = st.toggle(
            "FERPA Privacy Opt-Out (Disable Personal Data)",
            value=False,
            help="When on, your transcript is not read and the assistant receives no student data.",
        )
        terms = real_terms()
        selected_term = st.selectbox("Target Term", options=terms or ["(no term imported)"], index=0)
        max_units = st.slider("Max Units per Term", min_value=3.0, max_value=18.0, value=18.0, step=1.0)
        ollama_model = st.text_input("Local Ollama Model", value=DEFAULT_OLLAMA_MODEL)
        use_llm = st.checkbox("Use Local LLM (Ollama)", value=True)
        major_label = st.selectbox("Your major", MAJORS, key="major_choice")
        demo_id = None
        demo_standing = None
        if ferpa_opt_out:
            st.caption("FERPA opt-out is on: your transcript is not read or used, and the assistant receives no student data.")
            user_done = None
        else:
            roster = demo_roster()
            none_label = "None (use my own transcript)"
            choice = st.selectbox(
                "Demo student (synthetic data)",
                [none_label] + list(roster),
                key="demo_student",
                format_func=lambda k: k if k == none_label else (
                    f"{k} | {roster[k]['standing']} | GPA {roster[k]['cumulative_gpa']}"
                    + ("" if roster[k]["allows_profile_sharing"] else " | FERPA opted out")
                ),
            )
            if choice == none_label:
                user_done = render_transcript_box(st)
            else:
                demo_id = choice
                if roster[choice]["allows_profile_sharing"]:
                    user_done = demo_completed(roster[choice])
                    demo_standing = roster[choice]["standing"]
                    st.caption("Synthetic profile (not a real student). Its transcript and preferences are used.")
                else:
                    ferpa_opt_out = True
                    user_done = None
                    st.caption("This synthetic student opted out under FERPA: no personal data is used, only public catalog and aggregate trends.")

    major = major_key(major_label)
    effective_completed = None if ferpa_opt_out else user_done
    ip_courses = [] if (ferpa_opt_out or demo_id) else st.session_state.get("ip_courses", [])
    ip_note = (
        "Note: this response assumes the classes marked IP (in progress) on your transcript ("
        + ", ".join(ip_courses) + ") will be completed with a passing grade."
    ) if ip_courses else ""

    if "messages" not in st.session_state:
        st.session_state.messages = [{
            "role": "assistant",
            "content": (
                "Ask me about CSUN Computer Science/CIT degree rules, prerequisites, GE, electives by track, "
                "career and research-area advice, or a conflict-free schedule built from the real class search."
            ),
        }]
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    render_real_schedule_panel(st, selected_term, effective_completed, ferpa_opt_out, max_units)

    prompt = st.chat_input("Ask an advising question or request a conflict-free schedule...")
    if not prompt:
        return
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Working on your question..."):
            try:
                direct = bottleneck_answer(prompt) or recommender_answer(prompt, effective_completed, demo_standing) or dispatch(
                    prompt, selected_term, effective_completed, major, ferpa_opt_out, max_units=max_units,
                    is_schedule=lambda p: classify_intent(p) in ("schedule", "hybrid"),
                )
                if direct is not None:
                    text, kind = direct
                    if kind == "schedule":
                        text = schedule_markdown(text)
                    st.markdown(text)
                    extra = ge_reminder(effective_completed, major) if kind == "schedule" else ""
                else:
                    router = get_router(ollama_model=ollama_model)
                    resp = router.route(
                        query=prompt,
                        student_id=demo_id,
                        term=selected_term,
                        max_units=max_units,
                        force_privacy_opt_out=ferpa_opt_out,
                        use_llm=use_llm,
                    )
                    text = resp.summary_text
                    st.markdown(text)
                    st.caption(f"Intent: `{resp.intent}` | Privacy: `{resp.privacy_mode}`")
                    extra = ge_reminder(effective_completed, major)
                if extra:
                    st.info(extra)
                if ip_note:
                    st.caption(ip_note)
                saved = "\n\n".join(part for part in (text, extra, ip_note) if part)
                st.session_state.messages.append({"role": "assistant", "content": saved})
            except Exception as exc:
                err_msg = f"Error processing request: {exc}"
                st.error(err_msg)
                st.session_state.messages.append({"role": "assistant", "content": err_msg})


if __name__ == "__main__":
    main()
