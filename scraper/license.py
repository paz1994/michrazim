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
RX_SIVUG = re.compile(r"(?:סיווג|בסיווג|קבוצה|בקבוצה)\s*[_:\-]?\s*(\d{3})\s*[-–]?\s*%s" % G)  # בעל סיווג 100 ג2
RX_GOVFORM = re.compile(r"ענף\s*([1-5])\s*קבוצה\s*([אבג])\s*['׳]?\s*(\d{3})")  # scrambled: ענף1 קבוצה ג200 = 200 ג1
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
    for rx, order in ((RX_BRANCH_GRADE, "bg"), (RX_GRADE_BRANCH, "gb"), (RX_SIVUG, "bg"), (RX_COMPACT, "bg"), (RX_GOVFORM, "ngl")):
        for m in rx.finditer(t):
            if order == "bg":
                branch, letter, num = m.group(1), m.group(2), m.group(3)
            elif order == "ngl":
                num, letter, branch = m.group(1), m.group(2), m.group(3)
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
    if not reqs:  # PDFs with scrambled bidi order, e.g. ".1 בסיווג כספי ג100- בענף ראשי"
        for line in t.splitlines():
            if not re.search(r"סיווג", line) or not re.search(r"ענף|קבלן|פנקס", line + t[t.find(line) - 200:t.find(line)]):
                continue
            m = re.search(r"([אבג])\s*['׳]?\s*[-–]?\s*(\d{3})\s*[-–]", line) or re.search(r"(\d{3})\s*[-–]?\s*([אבג])(?!\s*['׳]?\s*[-–]?\s*\d)", line)
            if not m:
                continue
            letter, branch = (m.group(1), m.group(2)) if m.group(1).isalpha() else (m.group(2), m.group(1))
            d = re.search(r"^\s*\.?([1-5])(?!\d)", line) or re.search(r"[-–]\s*([1-5])(?!\d)", line[m.end():]) or re.search(r"(?<!\d)([1-5])\s*$", line)
            if d and 100 <= int(branch) <= 499 and (letter + d.group(1)) in GRADES:
                reqs.append({"branch": branch, "grade": letter + d.group(1)})
                snippet = line.strip()[:200]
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


# ---------------------------------------------------------------- סיור קבלנים
RX_TOUR = re.compile(r"(סיור\s*(?:ה)?(?:קבלנים|מציעים|ספקים)|מפגש\s*(?:ה)?(?:מציעים|קבלנים|ספקים)|כנס\s*(?:ה)?(?:מציעים|ספקים|קבלנים))")
RX_TOUR_NONE = re.compile(r"לא\s*(?:י(?:ת)?קיים|יערך|ייערך|מתוכנן)\s*(?:סיור|מפגש|כנס)|אין\s*סיור")
RX_MAND_YES = re.compile(r"חובה|תנאי\s*(?:סף|להגשת)|השתתפות\s*(?:ב\S+\s*)?הינה\s*חובה|יפסל|תיפסל")
RX_MAND_NO = re.compile(r"רשות|אינ[הו]\s*חובה|לא\s*חובה|אינה\s*מהווה\s*תנאי|אינה\s*תנאי")
RX_DATE = re.compile(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{2,4})")
RX_TIME = re.compile(r"(?<!\d)([0-2]?\d:[0-5]\d)(?!\d)")


def find_tour(text: str):
    if not text:
        return None
    t = re.sub(r"[ \t‏‎]+", " ", _fix_visual(text))
    for m in RX_TOUR.finditer(t):
        win = t[m.start(): m.start() + 260]
        if RX_TOUR_NONE.search(t[max(0, m.start() - 40): m.start() + 80]):
            return {"none": True, "snippet": win.split("\n")[0][:160]}
        d = RX_DATE.search(win)
        if not d:
            continue
        day, mon, yr = (int(x) for x in d.groups())
        yr = yr + 2000 if yr < 100 else yr
        if not (1 <= day <= 31 and 1 <= mon <= 12 and 2024 <= yr <= 2030):
            continue
        tm = RX_TIME.search(win[d.end() - m.start() if False else 0:])
        ctx = t[max(0, m.start() - 80): m.start() + 300]
        mand = True if RX_MAND_YES.search(ctx) and not RX_MAND_NO.search(ctx) else (False if RX_MAND_NO.search(ctx) else None)
        return {"none": False, "date": f"{yr}-{mon:02d}-{day:02d}", "time": tm.group(1) if tm else "",
                "mandatory": mand, "snippet": win.split("\n")[0][:180]}
    if RX_TOUR_NONE.search(t):
        return {"none": True, "snippet": ""}
    return None
