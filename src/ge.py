"""CSUN General Education (GE Plan, catalog years 2025 to present) gap reporting.

Source: https://catalog.csun.edu/general-education/ and /general-education/courses/ (2026-2027 catalog).
A pasted transcript never shows transfer, AP or IB credit, so every gap is a prompt to verify in the
Degree Progress Report, not a verdict. A course listed in several areas counts toward only one.
"""

import re


def _set(text: str) -> set[str]:
    return {item.strip() for item in text.split(",") if item.strip()}


AREAS = {
    "Area 1A English Composition": (3, 1, _set("AAS 113B, AAS 114B, AAS 115, AFRS 113B, AFRS 114B, AFRS 115, CAS 113B, CAS 114B, CAS 115, CHS 113B, CHS 114B, CHS 115, ENGL 113B, ENGL 114B, ENGL 115, GWS 115, LING 113B, QS 113B, QS 114B, QS 115")),
    "Area 1B Critical Thinking": (3, 1, _set("AAS 201, AFRS 204, AIS 210, CHS 202, COMS 225, ENGL 215, GEH 111HON, GWS 221, HIST 202, JS 220, PHIL 100, PHIL 110, PHIL 200, PHIL 210, PHIL 230, QS 201, RS 204, URBS 220")),
    "Area 1C Oral Communication": (3, 1, _set("AAS 151, AFRS 151, CAS 151, CHS 151, COMS 151, GWS 151, QS 151")),
    "Area 2 Mathematical Concepts and Quantitative Reasoning": (3, 1, _set("COMP 102, GEOG 206, MATH 102, MATH 103, MATH 105, MATH 106, MATH 131, MATH 140, MATH 140BUS, MATH 140SCI, MATH 141, MATH 150A, MATH 150SCA, MATH 255A, PHIL 135")),
    "Area 3A Arts": (3, 1, _set("ART 100, ART 103, ART 110, ART 114, ART 124A, ART 140, ART 141, ART 305, AFRS 246, AFRS 280, AFRS 351, ANTH 232, CHS 111, CHS 310, COMS 104, COMS 305, CTVA 210, CTVA 215, CTVA 309, CTVA 323, DANC 139A, DANC 144A, DANC 236, DANC 380, ENGL 208, ENGL 334, FCS 111, FLIT 151, FLIT 250, HUM 101, HUM 105, HUM 106, JS 300, KIN 139A, KIN 144A, KIN 236, KIN 380, LING 240, MUS 105, MUS 106HH, MUS 107, MUS 108, MUS 306, PHIL 170, PHIL 314, QS 334, TH 110, TH 111, TH 310, TH 335, TH 337")),
    "Area 3B Humanities": (3, 1, _set("AAS 220, AAS 321, AFRS 245, AFRS 343, AFRS 344, AFRS 346, AFRS 352, AIS 301, AIS 318, ANTH 222, ANTH 326, CAS 201, CHS 201, CHS 350, CHS 351, CHS 380, CHS 381, CHS 382, CLAS 315, CTVA 215, DH 120, DH 320, ENGL 105, ENGL 255, ENGL 258, ENGL 259, ENGL 275, ENGL 300, ENGL 316, ENGL 318, ENGL 322, ENGL 333, ENGL 334, ENGL 364, FLIT 151, FLIT 331, FLIT 381, GWS 100, GWS 230, GWS 351, HIST 150, HIST 151, HIST 303, HIST 304, HUM 101, HUM 105, HUM 106, JS 100, JS 255, JS 300, JS 333, LING 200, PHIL 140, PHIL 150, PHIL 164, PHIL 165, PHIL 170, PHIL 180, PHIL 201, PHIL 202, PHIL 240, PHIL 250, PHIL 260, PHIL 265, PHIL 280, PHIL 314, PHIL 325, PHIL 330, PHIL 332, PHIL 337, PHIL 349, PHIL 353, PHIL 354, QS 101, QS 205, QS 303, QS 334, RS 100, RS 101, RS 170, RS 225, RS 304, RS 307, RS 309, RS 310, RS 335, RS 350, RS 356, RS 357, RS 361, RS 362, RS 370, RTM 353, SUST 240, TH 333")),
    "Area 4 Social and Behavioral Sciences": (6, 2, _set("AAS 210, AAS 350, AFRS 201, AFRS 220, AFRS 221, AFRS 304, AFRS 361, AIS 222, ANTH 150, ANTH 151, ANTH 152, ANTH 153, ANTH 212, ANTH 250, ANTH 262, ANTH 302, ANTH 305, ANTH 319, ANTH 341, CADV 150, CADV 310, CADV 320, CAS 309, CAS 310, CAS 368, CAS 369, CHS 261, CHS 331, CHS 345, CHS 346, CHS 347, CHS 361, CHS 362, CHS 366, CHS 367, CJS 101, CJS 338, COMS 312, COMS 323, ECON 101, ECON 160, ECON 161, ECON 310, ECON 311, ECON 360, EED 300, FCS 141, FCS 253, FCS 256, FCS 318, FCS 340, FCS 357, FLIT 325, GEH 333HON, GEOG 107, GEOG 150, GEOG 170, GEOG 301, GEOG 321, GEOG 330, GEOG 351, GEOG 370, GWS 110, GWS 222, GWS 300, GWS 320, GWS 340, GWS 351, GWS 370, HIST 110, HIST 111, HIST 323, HIST 324, HIST 341, HIST 342, HIST 350, HIST 380, HIST 389, HSCI 132, HSCI 345, HSCI 369, JOUR 365, JS 318, JS 324, LING 100, LING 230, LING 309, LING 314CS, MKT 350, PHIL 305, PHIL 324, PHIL 391, POLS 156, POLS 225, POLS 310, POLS 350, POLS 380, PSY 150, PSY 200, PSY 312, PSY 352, PSY 365, RS 240, RTM 278, RTM 301, RTM 352, SOC 150, SOC 200, SOC 206, SOC 210, SOC 305, SOC 324, SUST 300, URBS 150, URBS 310, URBS 380")),
    "Area 4A/B U.S. Constitution and California Government": (3, 1, _set("AAS 347, AFRS 161, CHS 260, CHS 445, POLS 155, POLS 355, RS 255")),
    "Area 5A Physical Science": (3, 1, _set("ASTR 152, CHEM 100, CHEM 101, CHEM 102, CHEM 103, CHEM 104, GEOG 101, GEOG 103, GEOL 101, GEOL 110, GEOL 122, GEOL 125, PHYS 100A, PHYS 100B, PHYS 111, PHYS 220A, PHYS 220B, SCI 111, SUST 111")),
    "Area 5B Biological Science": (3, 1, _set("ANTH 151, BIOL 101, BIOL 106, BIOL 107, CADV 210, EOH 101, GEOL 110, GEOL 125")),
    "Area 5C Science Laboratory Activity": (1, 1, _set("ASTR 154L, BIOL 101L, BIOL 106L, BIOL 107L, CHEM 100L, CHEM 101L, CHEM 102L, CHEM 103L, CHEM 104L, GEOG 102, GEOG 105, GEOL 102, GEOL 112, GEOL 123, PHYS 100AL, PHYS 100BL, PHYS 220AL, PHYS 220BL, SCI 111L, SUST 111L")),
    "Upper-division GE (one Area 2 or Area 5 course)": (3, 1, _set("FCS 315, FCS 323, FCS 324, MATH 331, ANTH 341, ASTR 352, BIOL 306, BIOL 323, BIOL 324, BIOL 325, BIOL 327, BIOL 341, BIOL 362, BIOL 375, CM 336, EOH 353, GEH 333HON, GEOG 311, GEOG 316, GEOG 365, GEOG 366, GEOL 300, GEOL 324, GEOL 327, GEOL 344, HSCI 336, HSCI 337, HSCI 345, KIN 309, LING 303, LING 310, MSE 303, PHIL 325, PHYS 305, PHYS 331, QS 369, RS 366")),
    "CSUN Section F Comparative Cultural Studies and Foreign Languages": (6, 2, _set("AAS 100, AAS 102, AAS 340, AAS 345, AAS 360, AAS 362, AAS 375, AFRS 100, AFRS 226, AFRS 300, AFRS 320, AFRS 322, AFRS 324, AFRS 325, AFRS 366, AIS 101, AIS 304, AIS 318, AIS 333, ANTH 108, ANTH 308, ANTH 310, ANTH 315, ANTH 345, ARAB 101, ARAB 102, ARMN 101, ARMN 102, ARMN 310, ARMN 360, ART 112, ART 315, BLAW 391, CADV 320, CADV 360, CAS 100, CAS 102, CAS 311, CAS 365, CHIN 101, CHIN 102, CHS 100, CHS 101, CHS 102, CHS 246, CHS 333, CHS 364, CHS 365, CLAS 101L, COMS 356, COMS 360, DANC 384, ENGL 311, ENGL 318, ENGL 371, FLIT 150, FLIT 370, FLIT 371, FLIT 380, FREN 101, FREN 102, GEOG 318, GEOG 322, GEOG 324, GEOG 326, GEOG 334, GWS 100, GWS 110, GWS 300, GWS 351, HEBR 101, HEBR 102, HIST 161, HIST 185, HIST 192, HIST 210, HIST 349A, HIST 349B, HIST 369, ITAL 101, ITAL 102, ITAL 201, JAPN 101, JAPN 102, JAPN 201, JAPN 202, JAPN 204, JOUR 371, JOUR 372, JS 210, JS 306, JS 330, JS 335, JS 378, KIN 384, KIN 385, KOR 101, KOR 102, LING 250, LING 325, MEIS 100, MSE 302, MUS 309, MUS 310, PERS 101, PERS 102, PHIL 329, PHIL 332, PHIL 333, PHIL 343, PHIL 344, PHIL 348, POLS 197, POLS 321, POLS 332, QS 101, QS 208, QS 301, QS 303, QS 304, QS 375, RS 150, RS 306, RS 318, RS 365, RS 378, RS 380, RS 385, RS 390, RTM 310, RTM 330, RUSS 101, RUSS 102, SOC 306, SOC 307, SOC 335, SPAN 101, SPAN 102, SPAN 103, SPAN 220A, SPAN 220B, SPED 200SL, TH 325, TH 335, URBS 350")),
}
MAJOR_COVERED = {
    "Computer Science": ("Area 1B", "Area 2", "Area 5A", "Area 5B", "Area 5C", "Upper-division"),
    "Information Technology": ("Area 1B", "Area 2", "Upper-division"),
}
MAJOR_NOTE = {
    "Computer Science": ("As a Computer Science major, your required courses already cover GE Area 1B (PHIL 230), Area 2 (MATH 150A), "
                         "Areas 5A-5C (the lower-division science courses with labs) and upper-division GE (COMP 310), "
                         "so those are not listed as GE gaps. Source: CS B.S. program page, 2026-2027 catalog."),
    "Information Technology": ("As a Computer Information Technology major, completing the major satisfies GE Area 1B, "
                               "MATH 103, 150A or 255A satisfies Area 2, and CIT 360/L satisfies upper-division GE, "
                               "so those are not listed as GE gaps. The CIT major has no required science courses, so Areas 5A-5C "
                               "still apply. Source: CIT B.S. program page, 2026-2027 catalog."),
}
CAVEAT = ("Transfer, AP and IB credit, Ethnic Studies (3 units), Information Competence and the American Institutions rules "
          "don't appear on a pasted transcript, so confirm in your Degree Progress Report.")
GE_WORDS = re.compile(r"\b(general education|gen ed|gen-ed|ge)\b", re.IGNORECASE)


def _ids(completed: set[str]) -> set[str]:
    return {c.upper().replace("/L", "").strip() for c in completed}


def missing_areas(completed: set[str], major: str | None = None) -> list[str]:
    """GE areas the completed courses do not fill, after skipping areas the major already covers."""
    done = _ids(completed)
    skip = MAJOR_COVERED.get(major or "", ())
    active = {name: spec for name, spec in AREAS.items() if not name.startswith(skip)}
    order = sorted(active, key=lambda n: len(active[n][2] & done))
    used: set[str] = set()
    gaps: dict[str, str] = {}
    for name in order:
        units, need, courses = active[name]
        found = sorted((courses & done) - used)
        used.update(found[:need])
        if len(found) < need:
            partial = f"; {len(found)} of {need} courses shown" if need > 1 else ""
            gaps[name] = f"{name} ({units} units{partial})"
    return [gaps[name] for name in active if name in gaps]


def ge_reminder(completed: set[str] | None, major: str | None = None) -> str:
    """Short note about GE areas the transcript does not show; empty without a transcript."""
    if completed is None:
        return ""
    gaps = missing_areas(completed, major)
    if not gaps:
        return "GE reminder: your transcript shows courses for every GE area I can check. " + CAVEAT
    return "GE reminder: your transcript does not show a course for: " + "; ".join(gaps) + ". " + CAVEAT


def ge_answer(prompt: str, completed: set[str] | None, major: str | None = None) -> str | None:
    if not GE_WORDS.search(prompt):
        return None
    lines = ["CSUN General Education (GE Plan, 2026-2027 catalog) is 43 units. The areas are: 1A English Composition, "
             "1B Critical Thinking, 1C Oral Communication, 2 Mathematical Concepts, 3A Arts, 3B Humanities, "
             "4 Social and Behavioral Sciences (6 units), 4A/B U.S. Constitution and California Government, "
             "5A Physical Science, 5B Biological Science, 5C Science Lab, CSUN Section F (6 units), plus one upper-division "
             "Area 2 or 5 course. Areas 1A, 1B, 1C and 2 need a C- or better.",
             "Source: https://catalog.csun.edu/general-education/"]
    if major in MAJOR_NOTE:
        lines.append(MAJOR_NOTE[major])
    reminder = ge_reminder(completed, major)
    lines.append(reminder or "Paste your transcript in the sidebar and I will tell you which GE areas it does not show.")
    return "\n\n".join(lines)
