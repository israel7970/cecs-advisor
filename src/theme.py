"""Visual theme for the Streamlit app: dark background with neon red glow, a hero banner and example cards."""

NEON = "#FF2E4D"
NEON_SOFT = "#FF7A8C"
DEEP = "#8E1019"

CSS = f"""
<style>
.block-container {{ padding-top: 1.2rem; max-width: 1100px; }}
@keyframes pulse {{ 0%,100% {{ box-shadow: 0 0 14px {NEON}88, 0 0 34px {NEON}44, inset 0 0 18px #ffffff10; }}
                    50% {{ box-shadow: 0 0 24px {NEON}cc, 0 0 60px {NEON}66, inset 0 0 26px #ffffff18; }} }}
.hero {{ background: radial-gradient(circle at 12% 20%, #5a0a14 0%, #1a0508 55%, #0a0304 100%); color: #fff; border-radius: 18px;
        border: 2px solid {NEON}; padding: 26px 30px; display: flex; gap: 22px; align-items: center; animation: pulse 3.2s ease-in-out infinite; }}
.hero h1 {{ margin: 0 0 6px 0; font-size: 2rem; line-height: 1.15; color: #fff;
            text-shadow: 0 0 6px #fff, 0 0 16px {NEON}, 0 0 34px {NEON}; }}
.hero p {{ margin: 0; font-size: 1.02rem; color: #F6E4E7; max-width: 760px; }}
.hero .badges {{ margin-top: 12px; display: flex; flex-wrap: wrap; gap: 8px; }}
.hero .badge {{ color: #fff; background: #ff2e4d18; border: 1px solid {NEON}; padding: 3px 11px; border-radius: 999px; font-size: .82rem;
                box-shadow: 0 0 8px {NEON}77; }}
.hero svg {{ flex: 0 0 auto; filter: drop-shadow(0 0 6px {NEON}) drop-shadow(0 0 16px {NEON}); }}
.cards {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin: 18px 0 6px 0; }}
.card {{ border: 1px solid {NEON}99; border-radius: 12px; padding: 12px 14px; background: #12080a;
        box-shadow: 0 0 10px {NEON}55, inset 0 0 12px #ff2e4d12; transition: all .2s ease; }}
.card:hover {{ transform: translateY(-3px); border-color: {NEON}; box-shadow: 0 0 20px {NEON}, 0 0 44px {NEON}77; }}
.card .t {{ font-weight: 700; color: {NEON_SOFT}; margin-bottom: 3px; text-shadow: 0 0 8px {NEON}99; }}
.card .e {{ font-size: .88rem; color: #E6D6D9; font-style: italic; }}
.footnote {{ color: #A89A9C; font-size: .78rem; margin: 8px 0 14px 0; }}
section[data-testid="stSidebar"] {{ border-right: 2px solid {NEON}; box-shadow: 6px 0 28px {NEON}44; }}
section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 {{ color: {NEON_SOFT}; text-shadow: 0 0 10px {NEON}88; }}
div[data-testid="stChatMessage"] {{ border-radius: 14px; border: 1px solid {NEON}66; background: #12080a; padding: 8px 12px; margin-bottom: 10px;
        box-shadow: 0 0 10px {NEON}33; }}
div[data-testid="stChatInput"], div[data-testid="stChatInput"] > div {{ border-radius: 14px; }}
div[data-testid="stChatInput"] {{ border: 1px solid {NEON}; box-shadow: 0 0 14px {NEON}77; }}
.stButton > button, div[data-testid="stFileUploader"] button {{ background: #1a0508; color: #fff; border: 1.5px solid {NEON}; border-radius: 10px; font-weight: 700;
        box-shadow: 0 0 10px {NEON}99, inset 0 0 8px {NEON}33; text-shadow: 0 0 6px {NEON}; transition: all .15s ease; }}
.stButton > button:hover, div[data-testid="stFileUploader"] button:hover {{ background: {NEON}; color: #fff; border-color: #fff;
        box-shadow: 0 0 18px {NEON}, 0 0 42px {NEON}99; transform: translateY(-1px); }}
div[data-baseweb="select"] > div, div[data-baseweb="input"], textarea {{ border-color: {NEON}77 !important; }}
div[data-baseweb="select"] > div:focus-within, div[data-baseweb="input"]:focus-within, textarea:focus {{ box-shadow: 0 0 10px {NEON} !important; border-color: {NEON} !important; }}
div[data-testid="stExpander"] {{ border: 1px solid {NEON}88; border-radius: 12px; box-shadow: 0 0 10px {NEON}33; }}
div[data-testid="stAlert"] {{ border-radius: 12px; box-shadow: 0 0 10px {NEON}33; }}
a {{ color: {NEON_SOFT} !important; }}
@media (max-width: 760px) {{ .cards {{ grid-template-columns: 1fr; }} .hero {{ flex-direction: column; align-items: flex-start; }} }}
</style>
"""

CAP_SVG = (
    '<svg width="76" height="76" viewBox="0 0 64 64" aria-hidden="true">'
    '<polygon points="32,10 60,24 32,38 4,24" fill="#fff"/>'
    '<path d="M16 32v12c0 5 9 9 16 9s16-4 16-9V32l-16 8z" fill="#fff" opacity=".85"/>'
    '<rect x="55" y="25" width="3" height="20" fill="#fff"/><circle cx="56.5" cy="47" r="3" fill="#fff"/></svg>'
)

CARDS = [
    ("📅 Build a schedule", "Build me a schedule with COMP 182 and COMP 256, no Friday"),
    ("🎓 Check my GE", "What GE classes do I still need?"),
    ("🧭 Pick electives", "Recommend electives for the AI track"),
    ("🧩 Complement my plan", "I'm planning to take COMP 182 and COMP 256. What else goes well with them?"),
    ("🏷️ CIT domain emphasis", "Help me choose a domain emphasis"),
    ("💼 Careers and trends", "Which classes matter most for the current job market?"),
]


def apply_theme(st) -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def render_hero(st) -> None:
    badges = "".join(f'<span class="badge">{b}</span>' for b in
                     ("Real class-search sections", "Prerequisite checks", "GE tracker", "Zero time overlaps", "Private by design"))
    st.markdown(
        f'<div class="hero">{CAP_SVG}<div><h1>CSUN CECS Advisor &amp; Schedule Builder</h1>'
        "<p>CSUN's catalog and class search are confusing to piece together, so this app brings degree requirements, "
        "prerequisites, GE, electives and real class schedules into one place to make planning easier.</p>"
        f'<div class="badges">{badges}</div></div></div>',
        unsafe_allow_html=True,
    )
    cards = "".join(f'<div class="card"><div class="t">{t}</div><div class="e">“{e}”</div></div>' for t, e in CARDS)
    st.markdown(f'<div class="cards">{cards}</div>'
                '<div class="footnote">Unofficial student project, not affiliated with or endorsed by CSUN.'
                "</div>", unsafe_allow_html=True)
