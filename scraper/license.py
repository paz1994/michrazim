"""Finds the contractor-registry requirement (ענף + סיווג) in a tender's documents (תנאי סף).

Returns e.g. {"reqs": [{"branch": "100", "grade": "ג1"}], "none": False, "snippet": "..."}.
"""
import io
import re

GRADES = ["א1", "א2", "ב1", "ב2", "ג1", "ג2", "ג3", "ג4", "ג5"]

# grade written as ג'1 / ג1 / ג-1 / ג 1 / ג׳ 1
G = r"([אבג])\s*['׳`]?\s*[-–]?\s*([1-5])(?!\d)"
NEAR = 90  # characters between branch and grade

RX_BRANCH_GRADE = re.compile(r"ענף\s*(?:ראשי\s*|משנה\s*)?(?:מס['׳]?\s*|מספר\s*)?(\d{3})(?!\d)[^\n]{0,%d}?(?:סיווג|בסיווג|היקף|קבוצה|קבוצת|בקבוצה)[^\n\d]{0,25}?%s" % (NEAR, G))
RX_GRADE_BRANCH = re.compile(r"(?:סיווג|בסיווג|קבוצה|קבוצת|בקבוצה)[^\n\d]{0,20}?%s[^\n]{0,%d}?ענף\s*(?:ראשי\s*|משנה\s*)?(?:מס['׳]?\s*)?(\d{3})(?!\d)" % (G, NEAR))
RX_COMPACT = re.compile(r"(?<!\d)(\d{3})\s*[-–/]\s*%s" % G)  # 100-ג-1 / 100/ג1
RX_NONE = re.compile(r"אין (?:דרישה|צורך) (?:ל|ב)סיווג|ללא (?:דרישת )?סיווג|לא נדרש סיווג")
RX_REGISTRY = re.compile(r"רשם הקבלנים|רשום בפנקס|פנקס הקבלנים|קבלן רשום")


def _fix_visual(text: str) -> str:
    """Some PDFs come out in visual (reversed) order; add a reversed copy of each line so the regexes still hit."""
    lines = text.splitlines()
    rev = []
    for l in lines:
        if re.search(r"[א-ת]", l):
            r = l[::-1]
            r = re.sub(r"\d+", lambda m: m.group(0)[::-1], r)  # digits were not reversed in the first place
            rev.append(r)
    return text + "\n" + "\n".join(rev)


def find_requirements(text: str):
    if not text:
        return None
    t = re.sub(r"[ \t‏‎]+", " ", _fix_visual(text))
    reqs, snippet = [], ""
    for rx, order in ((RX_BRANCH_GRADE, "bg"), (RX_GRADE_BRANCH, "gb"), (RX_COMPACT, "bg")):
        for m in rx.finditer(t):
            if order == "bg":
                branch, letter, num = m.group(1), m.group(2), m.group(3)
            else:
                letter, num, branch = m.group(1), m.group(2), m.group(3)
            grade = letter + num
            if grade not in GRADES or not branch.isdigit() or not (100 <= int(branch) <= 499):
                continue
            item = {"branch": branch, "grade": grade}
            if item not in reqs:
                reqs.append(item)
                if not snippet:
                    a = max(t.rfind("\n", 0, m.start()) + 1, m.start() - 80)
                    b = t.find("\n", m.end())
                    snippet = t[a:min(b if b != -1 else len(t), m.end() + 60)].strip()
        if reqs:
            break
    none = bool(RX_NONE.search(t)) and not reqs
    if not reqs and not none:
        return {"reqs": [], "none": False, "registry": bool(RX_REGISTRY.search(t)), "snippet": ""}
    return {"reqs": reqs[:4], "none": none, "snippet": snippet[:220]}


def pdf_text(data: bytes, max_pages: int = 20) -> str:
    try:
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in r.pages[:max_pages])
    except Exception:
        return ""
