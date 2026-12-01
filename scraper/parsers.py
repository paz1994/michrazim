"""Text parsers for sources whose pages are plain text lists.

They take the page's visible text (Playwright inner_text) so they can be
tested offline against saved text samples in tests/.
"""
import re
from datetime import date

DATE_RE = re.compile(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{2,4})")
ZW = re.compile(r"[​‌‍‎‏﻿]")


def clean(s: str) -> str:
    return re.sub(r"[ \t]+", " ", ZW.sub("", s or "")).strip()


def to_iso(s: str):
    """'14.12.2026' / '14/12/26' -> '2026-12-14' (None if no valid date)."""
    m = DATE_RE.search(ZW.sub("", s or ""))
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    if y < 100:
        y += 2000
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def time_of(s: str):
    m = re.search(r"(\d{1,2}:\d{2})", s or "")
    return m.group(1) if m else ""


# ---------------------------------------------------------------- Clalit
def parse_clalit(text: str):
    """כללית – 'מכרזים פומביים - בינוי, תשתיות ונכסים'. Blocks separated by ===== lines."""
    text = ZW.sub("", text)
    blocks = re.split(r"\n\s*={10,}\s*\n", text)
    items = []
    for b in blocks:
        lines = [clean(l) for l in b.splitlines() if clean(l)]
        idx = next((i for i, l in enumerate(lines) if re.match(r"^(מכרז\b|קול קורא|הזמנה)", l)), None)
        if idx is None:
            continue
        title = lines[idx]
        body = "\n".join(lines[idx:])
        num = re.search(r"מס['׳]?\s*([\d\-/]+)", title)
        dl = re.search(r"מועד אחרון להגשת ההצעות\s*([\d/.\s]+?)\s*בשעה\s*(\d{1,2}:\d{2})", body)
        tour = re.search(r"סיור קבלנים\s*\(([^)]*)\)\s*:\s*([\d/.]+)\s*בשעה\s*(\d{1,2}:\d{2})", body)
        pub = re.search(r"תאריך פרסום:\s*([\d/.]+)", body)
        loc = re.search(r"מיקום:\s*(.+)", body)
        items.append({
            "title": title,
            "number": num.group(1) if num else "",
            "published": to_iso(pub.group(1)) if pub else None,
            "deadline": to_iso(dl.group(1)) if dl else None,
            "deadline_time": dl.group(2) if dl else "",
            "tour": (to_iso(tour.group(2)) if tour else None),
            "tour_note": (f"{'חובה' if 'חובה' in tour.group(1) else 'רשות'} {tour.group(3)}" if tour else ""),
            "location": loc.group(1) if loc else "",
        })
    return items


# ---------------------------------------------------------------- Maccabi
def parse_maccabi(text: str):
    """מכבי – both the RFQ list (איש קשר) and the tenders list (מספר מכרז)."""
    lines = [clean(l) for l in ZW.sub("", text).splitlines()]
    lines = [l for l in lines if l]
    items = []
    for i, l in enumerate(lines):
        if l not in ("איש קשר:", "מספר מכרז:") or i == 0:
            continue
        title = lines[i - 1]
        if title.startswith("נספח") and i >= 2:
            title = lines[i - 2]
        window = lines[i:i + 10]
        def after(label):
            for j, w in enumerate(window):
                if w == label and j + 1 < len(window):
                    return window[j + 1]
            return ""
        due = after("מועד אחרון להגשה:")
        items.append({
            "title": title,
            "number": after("מספר מכרז:"),
            "contact": after("איש קשר:"),
            "published": to_iso(after("מועד פרסום:")),
            "deadline": to_iso(due),
            "deadline_time": time_of(due),
            "kind": "מכרז" if l == "מספר מכרז:" else "בקשה להצעת מחיר",
        })
    return items
