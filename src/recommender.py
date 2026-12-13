"""Behavioral recommender mined from the synthetic student profiles.

Learns, from students.json: course popularity by standing, which courses tend
to follow which (next-term transitions), typical term position of each course,
and scheduling preferences. Deterministic, local, aggregate-only.

Evaluate:  PYTHONPATH=. python -m src.recommender --eval
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from src.generate_students import load_catalog, prereqs_met

ROOT = Path(__file__).resolve().parent.parent
NOT_PASSING = {"F", "W", "WU", "NC", "I", "IC", "D", "D+", "D-", "U"}
SEASON = {"Spring": 0, "Summer": 1, "Fall": 2}
PARAMS_PATH = ROOT / "data" / "recommender_params.json"


def load_params() -> dict:
    try:
        return json.loads(PARAMS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"alpha": 0.6, "gamma": 0.0}


def _term_key(term: str) -> tuple[int, int]:
    season, year = term.split()
    return int(year), SEASON.get(season, 0)


def student_terms(student: dict, passing_only: bool) -> list[set[str]]:
    by: dict[str, set[str]] = defaultdict(set)
    for e in student.get("transcript", []):
        ok = str(e.get("grade", "")).upper() not in NOT_PASSING
        by[e["term"]]
        if ok or not passing_only:
            by[e["term"]].add(e["course_id"])
    return [by[t] for t in sorted(by, key=_term_key)]


class Recommender:
    def __init__(self, students: list[dict], catalog: dict, alpha: float | None = None, gamma: float | None = None):
        params = load_params()
        self.alpha = params["alpha"] if alpha is None else alpha
        self.gamma = params["gamma"] if gamma is None else gamma
        self.entries = 0
        self.terms = 0
        self.catalog = catalog
        self.n = len(students)
        self.pop_all: Counter = Counter()
        self.pop_st: dict[str, Counter] = defaultdict(Counter)
        self.n_st: Counter = Counter()
        self.cond: dict[str, Counter] = defaultdict(Counter)
        self.denom: Counter = Counter()
        self.idx_sum: Counter = Counter()
        self.idx_n: Counter = Counter()
        self.time_pref: dict[bool, Counter] = {True: Counter(), False: Counter()}
        self.format_pref: dict[bool, Counter] = {True: Counter(), False: Counter()}
        self.n_work: Counter = Counter()
        for s in students:
            seq = student_terms(s, True)
            full = student_terms(s, False)
            st = s.get("standing", "")
            self.n_st[st] += 1
            self.entries += sum(len(x) for x in seq)
            self.terms += len(seq)
            for c in set().union(*seq) if seq else set():
                self.pop_all[c] += 1
                self.pop_st[st][c] += 1
            for i, term in enumerate(seq):
                for c in term:
                    self.idx_sum[c] += i + 1
                    self.idx_n[c] += 1
            for i in range(len(full) - 1):
                for c in seq[i]:
                    self.denom[c] += 1
                    for d in full[i + 1]:
                        self.cond[c][d] += 1
            w = bool(s.get("works_part_time"))
            self.n_work[w] += 1
            self.time_pref[w][s.get("time_preference", "no_preference")] += 1
            self.format_pref[w][s.get("format_preference", "no_preference")] += 1

    def expand(self, completed: set[str]) -> set[str]:
        out = set(completed)
        bases = {c.split("/")[0] for c in completed}
        for cid in self.catalog:
            if cid.split("/")[0] in bases:
                out.add(cid)
        return out

    def scores(self, completed: set[str], standing: str | None, alpha: float, gamma: float = 0.0) -> list[tuple[float, str]]:
        completed = self.expand(completed)
        est = len(completed) / max(1.0, self.entries / max(1, self.terms)) + 1
        n = self.n_st.get(standing or "")
        out = []
        for cid, course in self.catalog.items():
            if cid in completed or not prereqs_met(course, completed):
                continue
            pop = (self.pop_st[standing][cid] / n) if n else self.pop_all[cid] / max(1, self.n)
            ps = [self.cond[c][cid] / self.denom[c] for c in completed if self.denom.get(c)]
            cond = sum(ps) / len(ps) if ps else 0.0
            close = 1 / (1 + abs(self.idx_sum[cid] / self.idx_n[cid] - est)) if self.idx_n.get(cid) else 0.0
            out.append(((1 - alpha) * pop + alpha * cond + gamma * close, cid))
        out.sort(key=lambda x: (-x[0], x[1]))
        return out

    def recommend(self, completed: set[str] | None, standing: str | None = None, k: int = 5) -> list[dict]:
        done = self.expand(completed or set())
        alpha = self.alpha if done else 0.0
        n = self.n_st.get(standing or "")
        rows = []
        for score, cid in self.scores(done, standing, alpha, self.gamma)[:k]:
            pop = (self.pop_st[standing][cid] / n) if n else self.pop_all[cid] / max(1, self.n)
            best, best_p = None, 0.0
            for c in done:
                if self.denom.get(c):
                    p = self.cond[c][cid] / self.denom[c]
                    if p > best_p:
                        best, best_p = c, p
            rows.append({"course_id": cid, "title": self.catalog[cid].title, "pop": pop, "after": best, "after_p": best_p})
        return rows


_CACHE: dict = {}


def get_recommender() -> Recommender | None:
    if "rec" not in _CACHE:
        try:
            data = json.loads((ROOT / "data" / "students.json").read_text(encoding="utf-8"))
            catalog = load_catalog(ROOT / "data" / "catalog_courses.json")
            _CACHE["rec"] = Recommender(data["students"], catalog)
        except Exception:
            _CACHE["rec"] = None
    return _CACHE["rec"]


NOTE = "Learned from 500 synthetic student profiles (not real student records)."


def next_answer(rec: Recommender, completed: set[str] | None, standing: str | None) -> str:
    rows = rec.recommend(completed, standing, k=6)
    who = f"{standing} students" if standing else "students"
    lines = []
    for r in rows:
        extra = f"; often follows {r['after']} ({r['after_p']:.0%} of the time)" if r["after"] and r["after_p"] >= 0.1 else ""
        lines.append(f"- **{r['course_id']}** ({r['title']}): taken by {r['pop']:.0%} of {who}{extra}")
    head = "Suggested next courses based on your completed courses and what similar students took:" if completed else (
        "Common courses for students at this stage (paste your transcript or pick a demo student for personalized picks):"
    )
    return head + "\n\n" + "\n".join(lines) + f"\n\n{NOTE} Prerequisites are checked against the catalog."


def order_answer(rec: Recommender) -> str:
    rows = [(rec.idx_sum[c] / rec.idx_n[c], c) for c in rec.idx_n if rec.idx_n[c] >= 30 and c in rec.catalog]
    rows.sort()
    lines = [f"- Term {avg:.1f}: **{c}** ({rec.catalog[c].title})" for avg, c in rows[:12]]
    return "Typical course order (average term in which students take each course):\n\n" + "\n".join(lines) + f"\n\n{NOTE}"


def popular_answer(rec: Recommender) -> str:
    top = rec.pop_all.most_common(8)
    lines = [f"- **{c}** ({rec.catalog[c].title}): {n / rec.n:.0%} of students" for c, n in top if c in rec.catalog]
    return "Most commonly taken courses:\n\n" + "\n".join(lines) + f"\n\n{NOTE}"


def prefs_answer(rec: Recommender) -> str:
    def fmt(counter: Counter, n: int) -> str:
        return ", ".join(f"{k.replace('_', ' ')} {v / max(1, n):.0%}" for k, v in counter.most_common(3))

    lines = []
    for w, label in ((True, "Students who work part-time"), (False, "Students who do not work")):
        n = rec.n_work[w]
        lines.append(f"- **{label}** ({n}): time: {fmt(rec.time_pref[w], n)}; format: {fmt(rec.format_pref[w], n)}")
    return "Scheduling preferences by student type:\n\n" + "\n".join(lines) + f"\n\n{NOTE}"


NEXT_RE = re.compile(r"what (should|do|can) i take next|which (courses|classes) (should|do) i (take|need) next|what('s| is) (the )?next (course|class)|next (semester|term)'?s? (courses|classes)", re.I)
ORDER_RE = re.compile(r"(typical|usual|recommended|common|best) (course )?(order|sequence)|what order|order (to|should i) take|course order|course sequence", re.I)
POP_RE = re.compile(r"popular (courses|classes)|what (courses|classes) do (most )?students (usually |typically )?take|commonly taken", re.I)
PREF_RE = re.compile(r"students?.{0,20}prefer|time preferences?|format preferences?|morning or evening", re.I)


def recommender_answer(prompt: str, completed: set[str] | None = None, standing: str | None = None):
    if re.search(r"schedule", prompt, re.I):
        return None
    rec = None
    for rx, fn in (
        (NEXT_RE, lambda r: next_answer(r, completed, standing)),
        (ORDER_RE, order_answer),
        (POP_RE, popular_answer),
        (PREF_RE, prefs_answer),
    ):
        if rx.search(prompt):
            rec = rec or get_recommender()
            if rec is None:
                return None
            return fn(rec), "info"
    return None


def _run(rec: Recommender, students: list[dict], alpha: float, gamma: float, use_st: bool, rand: bool = False):
    import random

    tot = {"hit3": 0.0, "prec3": 0.0, "rec5": 0.0, "mrr": 0.0}
    cases = 0
    for s in students:
        full = student_terms(s, False)
        passed = student_terms(s, True)
        hist: set[str] = set()
        for i in range(len(full)):
            tg = full[i] & set(rec.catalog)
            if i >= 1 and tg:
                ranked = [c for _, c in rec.scores(hist, s["standing"] if use_st else None, alpha, gamma)]
                if rand:
                    random.Random(cases).shuffle(ranked)
                top3, top5 = set(ranked[:3]), set(ranked[:5])
                tot["hit3"] += bool(top3 & tg)
                tot["prec3"] += len(top3 & tg) / 3
                tot["rec5"] += len(top5 & tg) / len(tg)
                first = next((r + 1 for r, c in enumerate(ranked) if c in tg), None)
                tot["mrr"] += 1 / first if first else 0.0
                cases += 1
            hist |= passed[i]
    return {k: v / max(1, cases) for k, v in tot.items()}, cases


def evaluate() -> None:
    data = json.loads((ROOT / "data" / "students.json").read_text(encoding="utf-8"))
    catalog = load_catalog(ROOT / "data" / "catalog_courses.json")
    students = sorted(data["students"], key=lambda s: s["student_id"])
    test, val = students[0::5], students[1::5]
    train = [s for i, s in enumerate(students) if i % 5 not in (0, 1)]
    rec_tr = Recommender(train, catalog, 0.0, 0.0)
    best, best_key = (0.0, 0.0), (-1.0, -1.0)
    for alpha in (0.0, 0.3, 0.6, 1.0):
        for gamma in (0.0, 0.5, 1.0, 2.0, 4.0):
            m, _ = _run(rec_tr, val, alpha, gamma, True)
            if (m["rec5"], m["prec3"]) > best_key:
                best, best_key = (alpha, gamma), (m["rec5"], m["prec3"])
    alpha, gamma = best
    PARAMS_PATH.write_text(json.dumps({"alpha": alpha, "gamma": gamma, "tuned_on": "validation recall@5"}))
    rec = Recommender([s for i, s in enumerate(students) if i % 5 != 0], catalog, alpha, gamma)
    print(f"Tuned on {len(val)} validation students: alpha={alpha}, gamma={gamma}")
    rows = [
        ("Random eligible course", 0.0, 0.0, False, True),
        ("Global popularity", 0.0, 0.0, False, False),
        ("Popularity by standing", 0.0, 0.0, True, False),
        ("Learned (history+stage+standing)", alpha, gamma, True, False),
    ]
    print(f"Held-out test: {len(test)} students (never used for tuning or training)")
    print(f"{'Model':34} {'hit@3':>7} {'prec@3':>8} {'recall@5':>9} {'MRR':>6}")
    for name, a, g, st, rnd in rows:
        m, n = _run(rec, test, a, g, st, rnd)
        print(f"{name:34} {m['hit3']:7.1%} {m['prec3']:8.1%} {m['rec5']:9.1%} {m['mrr']:6.3f}")
    print(f"({n} next-term prediction cases)")


if __name__ == "__main__":
    if "--eval" in sys.argv:
        evaluate()
    else:
        print(__doc__)
