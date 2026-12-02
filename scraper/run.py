"""Daily tender collector.

Runs every source with a real (headless) browser, normalises the rows,
tags them (construction kind + area) and writes:
  docs/data/tenders.json  – open tenders shown on the site
  docs/data/status.json   – per-source result, so broken sources are visible
"""
import hashlib
import json
import re
import pathlib
import sys
import time
import traceback
from datetime import date, datetime, timezone, timedelta

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from classify import area_of, kind_of  # noqa: E402
from parsers import parse_clalit, parse_maccabi, time_of, to_iso  # noqa: E402
from license import find_requirements, pdf_text  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = pathlib.Path(__file__).parent / "js"
OUT = ROOT / "docs" / "data"
IL = timezone(timedelta(hours=2))
TODAY = datetime.now(IL).date()

GOV_SEARCH = ("https://mr.gov.il/ilgstorefront/he/search/?s=TENDER&q="
              "%3AupdateDate%3Astatus%3A%D7%A4%D7%95%D7%A8%D7%A1%D7%9D"   # פורסם
              "%3Astatus%3A%D7%A2%D7%95%D7%93%D7%9B%D7%9F"                 # עודכן
              "%3Astatus%3A%D7%97%D7%93%D7%A9"                             # חדש
              "%3Astatus%3A%D7%91%D7%A2%D7%93%D7%9B%D7%95%D7%9F")          # בעדכון
CLALIT_URL = "https://www.clalit.co.il/he/info/tenders/Pages/public_binui.aspx"
MACCABI_URL = "https://www.maccabi4u.co.il/bids/"


def js(name):
    return (JS / name).read_text(encoding="utf-8")


def uid(*parts):
    return hashlib.sha1("|".join(p or "" for p in parts).encode()).hexdigest()[:12]


# ------------------------------------------------------------------ sources
def src_gov(page):
    page.goto(GOV_SEARCH, wait_until="domcontentloaded", timeout=90000)
    page.wait_for_selector(".result-container", timeout=60000)
    rows = page.evaluate(js("govil.js"), GOV_SEARCH)
    out = []
    for r in rows:
        out.append({
            "source": "gov", "source_name": "מערכת המכרזים הממשלתית",
            "publisher": r["publisher"], "title": r["title"], "number": r["number"] or r["id"],
            "url": r["url"], "published": to_iso(r["published"]),
            "deadline": to_iso(r["deadline"]), "deadline_time": time_of(r["deadline"][10:] if r["deadline"] else ""),
            "status": r["status"], "type": r["type"],
        })
    return out


def src_clalit(page):
    text = ""
    for attempt in range(3):  # the site sometimes serves a blank/challenge page first
        page.goto(CLALIT_URL, wait_until="domcontentloaded", timeout=90000)
        try:
            page.wait_for_function("document.body && document.body.innerText.includes('מועד אחרון')", timeout=30000)
        except Exception:
            pass
        text = page.inner_text("body")
        if "מועד אחרון" in text:
            break
        page.wait_for_timeout(5000)
    out = []
    for r in parse_clalit(text):
        r.update({"source": "clalit", "source_name": "כללית – בינוי, תשתיות ונכסים",
                  "publisher": "שירותי בריאות כללית", "url": CLALIT_URL})
        out.append(r)
    return out


def src_maccabi(page):
    page.goto(MACCABI_URL, wait_until="domcontentloaded", timeout=90000)
    page.wait_for_timeout(2500)
    texts = [page.inner_text("body")]
    try:  # second tab: formal tenders
        page.get_by_text("מכרזים", exact=True).last.click(timeout=8000)
        page.wait_for_timeout(2000)
        texts.append(page.inner_text("body"))
    except Exception:
        pass
    seen, out = set(), []
    for t in texts:
        for r in parse_maccabi(t):
            if r["title"] in seen:
                continue
            seen.add(r["title"])
            r.update({"source": "maccabi", "source_name": "מכבי – מכרזים ורכש",
                      "publisher": "מכבי שירותי בריאות", "url": MACCABI_URL})
            out.append(r)
    return out


def src_generic(url, name, publisher):
    """For sites without a dedicated parser yet: heuristic extraction, kept only with a future deadline."""
    def run(page):
        page.goto(url, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(4000)
        rows = page.evaluate(js("generic.js"))
        if not rows:  # wrong page? follow the site's own "מכרזים" link once
            link = page.locator("a", has_text="מכרזים").first
            if link.count():
                href = link.get_attribute("href")
                if href:
                    page.goto(page.url if href.startswith("#") else href if href.startswith("http")
                              else page.url.split("/", 3)[0] + "//" + page.url.split("/", 3)[2] + "/" + href.lstrip("/"),
                              wait_until="domcontentloaded", timeout=90000)
                    page.wait_for_timeout(4000)
                    rows = page.evaluate(js("generic.js"))
        out = []
        for r in rows:
            if not r.get("deadline") or len(r["title"]) < 15 or "לחצו כאן" in r["title"]:
                continue
            out.append({"source": "generic", "source_name": name, "publisher": publisher,
                        "title": r["title"], "number": r.get("number", ""), "url": r["url"],
                        "deadline": r["deadline"], "deadline_time": "", "published": None,
                        "note": "חולץ אוטומטית – כדאי לוודא באתר המקור"})
        return out
    return run


SOURCES = [
    ("gov", "מערכת המכרזים הממשלתית (משרדים ובתי חולים ממשלתיים)", src_gov),
    ("clalit", "כללית – בינוי, תשתיות ונכסים", src_clalit),  # url kept for the manual link below
    ("maccabi", "מכבי – מכרזים ורכש", src_maccabi),
]
# Extra sites get added here as dedicated parsers are written (see sources_todo.md).
for key, name, url, pub in json.loads((pathlib.Path(__file__).parent / "generic_sources.json").read_text(encoding="utf-8")):
    SOURCES.append((key, name, src_generic(url, name, pub)))


# ------------------------------------------------------------------ tagging + licence (תנאי סף)
def tag(all_items, prev, now):
    tenders = []
    for r in all_items:
        if r.get("deadline") and r["deadline"] < TODAY.isoformat():
            continue
        if r.get("status") in ("סגור", "מבוטל", "חלף מועד הגשה"):
            continue
        r["id"] = uid(r["source"], r.get("number"), r["title"])
        r["kind"] = kind_of(r["title"])
        r["area"], r["in_area"] = area_of(r["title"], r.get("publisher", ""), r.get("location", ""))
        r["first_seen"] = prev.get(r["id"], {}).get("first_seen", now)
        tenders.append(r)
    return tenders


DOC_GOOD = re.compile(r"מודעה|נוסח פרסום|פרסום|מסמכי (?:מכרז|הליך|ההליך)|הזמנה|תנאי|חוברת|מכרז")
DOC_SKIP = re.compile(r"כתב (?:ה)?כמויות|מפרט|תכני|תוכני|שרטוט|נספח בטיחות|הבהרות|פרוטוקול|dwg|xls", re.I)
CACHE_FILE = OUT / "license_cache.json"


def _doc_links(page):
    """PDF / attachment links on a tender page: [(name, absolute_url)]"""
    return page.evaluate("""() => {
        const seen = new Set(), out = [];
        for (const a of document.querySelectorAll('a[href]')) {
            const h = a.href, n = (a.innerText || a.title || '').replace(/\\s+/g, ' ').trim();
            if (!/\\.pdf($|\\?)|\\/attachment\\/|download|getfile|\\.ashx/i.test(h)) continue;
            if (seen.has(h)) continue; seen.add(h);
            const box = a.closest('.swiper-slide, li, tr, .document, div');
            out.push([(box ? box.innerText : n).replace(/\\s+/g, ' ').trim().slice(0, 200) || decodeURIComponent(h.split('/').pop()), h]);
        }
        return out;
    }""")


def licence_for(ctx, t):
    page = ctx.new_page()
    try:
        page.goto(t["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1500)
        found = find_requirements(page.inner_text("body"))
        if found and (found["reqs"] or found["none"]):
            found["from"] = "דף המכרז"
            return found
        links = _doc_links(page)
        links = [l for l in links if not DOC_SKIP.search(l[0] + " " + l[1])]
        links.sort(key=lambda l: 0 if DOC_GOOD.search(l[0] + " " + l[1]) else 1)
        last = found
        for name, href in links[:4]:
            try:
                r = ctx.request.get(href, timeout=60000)
                if not r.ok or len(r.body()) > 15_000_000:
                    continue
                body = r.body()
                if not body.startswith(b"%PDF"):
                    continue
                f = find_requirements(pdf_text(body))
                if f and (f["reqs"] or f["none"]):
                    f["from"] = name[:80]
                    return f
                last = f or last
            except Exception:
                continue
        return last or {"reqs": [], "none": False}
    finally:
        page.close()


def enrich_licenses(ctx, tenders, status, budget_seconds=900):
    """Look up ענף+סיווג for construction tenders. Cached per tender, so each one is read once."""
    try:
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    t0, done, hits = time.time(), 0, 0
    todo = [t for t in tenders if t["kind"] == "ביצוע" and t.get("url") and t["id"] not in cache]
    for t in todo:
        if time.time() - t0 > budget_seconds:
            break
        try:
            cache[t["id"]] = licence_for(ctx, t) or {"reqs": [], "none": False}
        except Exception as e:
            cache[t["id"]] = {"reqs": [], "none": False, "error": str(e)[:150]}
        done += 1
        hits += bool(cache[t["id"]].get("reqs") or cache[t["id"]].get("none"))
    live = {t["id"] for t in tenders}
    cache = {k: v for k, v in cache.items() if k in live}
    for t in tenders:
        if t["id"] in cache:
            t["license"] = cache[t["id"]]
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    status.append({"key": "license", "name": "חילוץ סיווג קבלני מתנאי הסף", "ok": True,
                   "found": hits, "checked_now": done, "pending": len(todo) - done,
                   "seconds": round(time.time() - t0, 1)})


# ------------------------------------------------------------------ main
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    prev = {}
    prev_file = OUT / "tenders.json"
    if prev_file.exists():
        try:
            for t in json.loads(prev_file.read_text(encoding="utf-8"))["tenders"]:
                prev[t["id"]] = t
        except Exception:
            pass

    all_items, status = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(
            locale="he-IL", timezone_id="Asia/Jerusalem", viewport={"width": 1366, "height": 900},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"))
        for key, name, fn in SOURCES:
            page = ctx.new_page()
            t0 = time.time()
            try:
                rows = fn(page)
                st = {"key": key, "name": name, "ok": True, "found": len(rows),
                      "seconds": round(time.time() - t0, 1)}
                if not rows:  # keep a text sample so a broken parser can be fixed
                    try:
                        st["url"] = page.url
                        st["title"] = page.title()
                        st["html_len"] = len(page.content())
                        st["sample"] = page.inner_text("body")[:4000]
                        if st["html_len"] < 3000:
                            st["ok"] = False
                            st["error"] = "האתר חוסם גישה אוטומטית – לבדוק ידנית בקישור"
                    except Exception:
                        pass
                status.append(st)
                all_items.extend(rows)
            except Exception as e:  # keep going; the site shows which source failed
                status.append({"key": key, "name": name, "ok": False, "found": 0,
                               "error": f"{type(e).__name__}: {str(e)[:300]}",
                               "seconds": round(time.time() - t0, 1)})
                traceback.print_exc()
            finally:
                page.close()

        now = datetime.now(IL).isoformat(timespec="minutes")
        tenders = tag(all_items, prev, now)
        enrich_licenses(ctx, tenders, status)
        browser.close()
    tenders.sort(key=lambda r: (r.get("deadline") or "9999"))


    # If every source failed, keep yesterday's data instead of publishing an empty site.
    if not tenders and prev:
        print("All sources empty – keeping previous data", file=sys.stderr)
        tenders = [t for t in prev.values() if (t.get("deadline") or "9999") >= TODAY.isoformat()]

    (OUT / "tenders.json").write_text(json.dumps(
        {"updated": now, "count": len(tenders), "tenders": tenders}, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "status.json").write_text(json.dumps(
        {"updated": now, "sources": status}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
