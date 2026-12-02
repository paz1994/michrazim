"""Municipal tender pages (עיריות ומועצות). One generic engine + a per-city list of start URLs."""
import json
import pathlib
import re
from datetime import datetime

from parsers import to_iso, time_of
from license import find_tour, pdf_text

HERE = pathlib.Path(__file__).parent
MUNI_JS = (HERE / "js" / "muni.js").read_text(encoding="utf-8")

_DATE = r"[^\d]{0,60}?(\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{2,4})(?:[^\d]{0,25}?(\d{1,2}:\d{2}))?"
DL_STRICT = re.compile(r"(?:מועד(?:\s*ה)?\s*אחרון\s*(?:ל|ה)?הגש|ניתן\s*להגיש\s*(?:את\s*)?(?:ה)?הצעות\s*עד|תאריך\s*(?:ה)?סגירה|סגירת\s*(?:ה)?מכרז|"
                       r"מועד\s*(?:ה)?הגשת\s*(?:ה)?הצעות|תאריך\s*אחרון\s*להגש)" + _DATE)
DL_LOOSE = re.compile(r"(?:מועד\s*(?:ה)?אחרון|להגשת\s*(?:ה)?הצעות|הגשת\s*(?:ה)?הצעות|יש\s*להגיש|תיבת\s*(?:ה)?מכרזים)" + _DATE)
TITLE_OK = re.compile(r"מכרז(?!ים\s*$)|קול[\s-]קורא|פני(?:י)?ה|בקשה|הזמנה|RFP|RFI")


NUM = re.compile(r"(?:מס['׳]?|מספר)\s*([\d]{1,4}\s*[/\-.]\s*\d{2,4}|\d{1,4})")


def deadline_in(text: str):
    m = DL_STRICT.search(text or "") or DL_LOOSE.search(text or "")
    if not m:
        return None, ""
    return to_iso(m.group(1)), (m.group(2) or "")


def parse_items(rows, src_url):
    out = []
    for r in rows:
        title = re.split(r"\s(?:תאריך פרסום|תאריך עדכון|מספר מכרז|ניתן להגיש|מועד אחרון|סטטוס המכרז|לפרטים נוספים)", r["title"])[0].strip()
        if not TITLE_OK.search(title):
            continue
        dl, tm = (to_iso(r["deadline_hint"]), time_of(r["deadline_hint"])) if r.get("deadline_hint") else deadline_in(r["text"])
        if not dl and len(r["text"]) < 400:  # short list row: "title  152/2026  11/12/2026"
            ds = sorted(d for d in (to_iso(m.group(0)) for m in re.finditer(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}", r["text"])) if d)
            dl = ds[-1] if ds else None
        num = r.get("number") or (NUM.search(title).group(1).replace(" ", "") if NUM.search(title) else "")
        item = {"title": title, "number": num, "url": r.get("href") or src_url, "deadline": dl, "deadline_time": tm,
                "_text": r["text"]}
        tour = find_tour(r["text"])
        if tour and not tour.get("none"):
            item["tour"] = tour["date"]
            item["tour_note"] = " ".join(x for x in [{True: "חובה", False: "רשות"}.get(tour.get("mandatory"), ""), tour.get("time", "")] if x)
            item["tour_mandatory"] = tour.get("mandatory")
        out.append(item)
    return out


def scrape_city(page, key, name, urls, max_follow=15, city=None, kind="עירייה"):
    """Collects open tenders for one city. Follows item links when the list itself has no deadline."""
    items, seen = [], set()
    for u in urls:
        page.goto(u, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(1500)
        for it in parse_items(page.evaluate(MUNI_JS), page.url):
            if it["title"] in seen:
                continue
            seen.add(it["title"])
            items.append(it)
    # landing page with no list? follow its "רשימת המכרזים" / "מכרזים פומביים" link (up to 2 hops)
    hops = 0
    while not items and hops < 2:
        hops += 1
        link = page.evaluate("""() => {
            const ok = /רשימת (?:ה)?מכרזים|מכרזים פומביים|מכרזים פתוחים|מכרזים פעילים|^מכרזים\\|?$|^פומביים$/;
            const bad = /דרוש|כוח אדם|כ"א|ארכיון|סגורים|תוצאות|פטור/;
            for (const a of document.querySelectorAll('main a[href], article a[href], #content a[href], .content a[href], a[href]')) {
                const t = (a.innerText || '').replace(/[>»\\s]+/g, ' ').trim();
                if (ok.test(t) && !bad.test(t) && a.href.startsWith('http') && a.href.split('#')[0] !== location.href.split('#')[0]) return a.href;
            }
            return null;
        }""")
        if not link:
            break
        page.goto(link, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(1500)
        for it in parse_items(page.evaluate(MUNI_JS), page.url):
            if it["title"] not in seen:
                seen.add(it["title"])
                items.append(it)
    followed = 0
    for it in items:
        if it["deadline"] or followed >= max_follow:
            continue
        href = it["url"]
        if not href or href.split("#")[0] in [u.split("#")[0] for u in urls]:
            continue
        try:
            followed += 1
            if href.lower().split("?")[0].endswith((".doc", ".docx")):
                continue
            r = page.context.request.get(href, timeout=45000)
            body = r.body() if r.ok else b""
            if body.startswith(b"%PDF"):
                txt = pdf_text(body, max_pages=6)
            else:
                page.goto(href, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(1200)
                txt = page.inner_text("body")
            dl, tm = deadline_in(txt)
            if dl:
                it["deadline"], it["deadline_time"] = dl, tm
            if not it.get("tour"):
                tour = find_tour(txt)
                if tour and not tour.get("none"):
                    it["tour"] = tour["date"]
                    it["tour_note"] = " ".join(x for x in [{True: "חובה", False: "רשות"}.get(tour.get("mandatory"), ""), tour.get("time", "")] if x)
                    it["tour_mandatory"] = tour.get("mandatory")
        except Exception:
            continue
    # same tender listed twice (card + link): keep the copy that has a deadline
    best = {}
    for it in items:
        k = it["number"] or it["title"]
        if k not in best or (not best[k]["deadline"] and it["deadline"]):
            best[k] = it
    items = list(best.values())
    out = []
    for it in items:
        it.pop("_text", None)
        label = (f"עיריית {name}" if kind == "עירייה" and not name.startswith(("מועצה", "החברה")) else name)
        it.update({"source": "muni-" + key, "source_name": label, "publisher": name, "location": city or name})
        if not it["deadline"]:
            # old tenders without a date stay off the list: keep only ones numbered this year / last year's end
            yrs = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", it["title"] + " " + (it.get("number") or ""))]
            yrs += [2000 + int(y) for y in re.findall(r"/(\d\d)(?!\d)", it.get("number") or "")]
            if yrs and max(yrs) < datetime.now().year:
                continue
            it["note"] = "לא נמצא מועד הגשה – לבדוק באתר"
        out.append(it)
    return out


def load_config():
    return json.loads((HERE / "muni_sources.json").read_text(encoding="utf-8"))
