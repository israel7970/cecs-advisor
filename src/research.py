"""Web-informed answers to career, trend and research-area questions.

The topic (never any student data) is searched on the web with the free ddgs package. Skills that the results
mention are counted and shown with their sources, and real catalog courses that match those skills are listed.
The courses come from the catalog by keyword match, not from the language model.
"""

import logging
import re
from datetime import date

from src.mdfmt import md_lines
from src.elective_tracks import RULES, format_courses, program_for, rank_courses

LOGGER = logging.getLogger(__name__)

RESEARCH_INTENT = re.compile(
    r"\b(most (beneficial|relevant|useful|valuable|important)|job market|in[- ]demand|trend(s|ing)?|"
    r"research (in|on|about|area)|industry|careers?|future[- ]proof|emerging|worth learning)\b", re.IGNORECASE)
TOPIC = re.compile(r"research (?:in|on|about)\s+(?:the\s+)?(?:area of\s+)?(.+?)(?:\s+area|\?|\.|$)", re.IGNORECASE)
STOP = {"and", "the", "area", "field", "of", "in", "for", "computer", "science", "research", "classes", "courses", "take"}
TERMS = [
    ("machine learning / AI", r"machine learning|\bai\b|artificial intelligence|deep learning|neural", ["machine learning", "artificial intelligence", "neural", "deep learning", "data mining", "pattern recognition"]),
    ("generative AI / LLMs", r"generative|\bllms?\b|large language", ["natural language", "machine learning", "neural", "artificial intelligence"]),
    ("cloud computing / DevOps", r"cloud|\baws\b|azure|kubernetes|devops", ["cloud", "distributed", "virtual", "network", "operating system"]),
    ("cybersecurity", r"cyber|security|zero trust", ["security", "cryptograph", "forensic", "privacy", "network"]),
    ("data engineering / analytics", r"data engineer|data analy|big data|\bsql\b|data science", ["database", "data mining", "big data", "information retrieval", "data management"]),
    ("software engineering", r"software engineer|full[- ]stack|agile|testing", ["software", "testing", "agile", "development"]),
    ("web / mobile development", r"mobile|web develop|front[- ]end|react", ["web", "mobile", "user interface"]),
    ("embedded / IoT / robotics", r"embedded|\biot\b|internet of things|robot", ["embedded", "robot", "real-time", "sensor"]),
    ("computer vision / graphics", r"computer vision|graphics|augmented|virtual reality", ["vision", "graphics", "image", "visual", "game"]),
    ("distributed systems / networking", r"distributed|networking|5g", ["network", "distributed", "parallel", "operating system"]),
    ("IT operations / systems administration", r"system admin|sysadmin|it operations|infrastructure|help desk|itil|it support", ["operating system", "network", "virtual", "cloud", "security"]),
    ("quantum computing", r"quantum", ["quantum", "algorithm", "cryptograph"]),
    ("blockchain", r"blockchain|web3", ["blockchain", "cryptograph", "distributed"]),
]


def is_research_request(prompt: str) -> bool:
    return bool(RESEARCH_INTENT.search(prompt))


def search_web(query: str, max_results: int = 8) -> list[dict]:
    try:
        from ddgs import DDGS
        return list(DDGS().text(query, max_results=max_results))
    except Exception as exc:
        LOGGER.warning("web search failed for %r: %s", query, exc)
        return []


def build_queries(prompt: str, program: str = "Computer Science") -> tuple[list[str], str | None]:
    year = date.today().year
    field = "information technology" if program == "Information Technology" else "computer science"
    match = TOPIC.search(prompt)
    topic = match.group(1).strip() if match else None
    if topic:
        return [f"{topic} research topics {field} {year}", f"skills needed for {topic} research graduate school"], topic
    return [f"most in-demand {field} skills {year} job market", f"emerging {field} technology trends and careers {year}"], None


def answer_research(prompt: str, completed: set[str] | None, major: str | None, search=search_web) -> str:
    program = program_for(prompt, major)
    queries, topic = build_queries(prompt, program)
    results: list[dict] = []
    for query in queries:
        results.extend(search(query))
    seen_urls, unique = set(), []
    for item in results:
        url = item.get("href") or item.get("url") or ""
        if url and url not in seen_urls:
            seen_urls.add(url)
            unique.append(item)
    counts = []
    for name, pattern, keywords in TERMS:
        hits = sum(1 for r in unique if re.search(pattern, f"{r.get('title', '')} {r.get('body', '')}".lower()))
        if hits:
            counts.append((hits, name, keywords))
    counts.sort(key=lambda x: -x[0])
    top = counts[:5]
    keywords = [kw for _, _, kws in top for kw in kws]
    if topic:
        keywords += [w for w in re.findall(r"[a-z]{4,}", topic.lower()) if w not in STOP]
    program = program_for(prompt, major)
    lines = []
    if unique:
        lines.append(f"What the web says (searched {date.today().isoformat()}; topic only, none of your student data was sent):")
        lines += [f"- {name}: mentioned in {hits} of {len(unique)} sources" for hits, name, _ in top] or ["- The results did not name specific skills I could count."]
    else:
        lines.append("I could not reach the web search right now, so the list below uses only the catalog and your topic words.")
        if not topic:
            keywords = [kw for _, _, kws in TERMS[:6] for kw in kws]
    ranked = rank_courses(program, keywords, completed)
    if ranked:
        lines.append(f"\nMatching courses in the {RULES[program]['label'].lower()} (2026-2027 catalog):")
        lines += format_courses(ranked, completed)
        lines.append("Courses are matched to these skills by catalog title and description, and you should confirm fit with a faculty advisor.")
    else:
        lines.append("\nI found no catalog electives matching those skills.")
    if completed is None:
        lines.append("Prerequisites were not checked against a transcript; verify them yourself.")
    if unique:
        lines.append("\nSources:")
        lines += [f"- [{(r.get('title') or 'result')[:90]}]({r.get('href') or r.get('url')})" for r in unique[:6]]
    return md_lines(lines)
