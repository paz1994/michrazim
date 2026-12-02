"""One-off discovery run: for every municipality, open its site, find the tenders page(s)
and save what's there to probe/<key>/ so dedicated parsers can be written offline.

probe/<key>/summary.json – which URL loaded, candidate tender links, pages saved
probe/<key>/page<N>.txt  – visible text of each candidate page
probe/<key>/page<N>.html – the rendered HTML (trimmed)
"""
import json
import pathlib
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "probe"
MUNIS = json.loads((pathlib.Path(__file__).parent / "munis.json").read_text(encoding="utf-8"))
ONLY = set(sys.argv[1:])

LINK_OK = re.compile(r"מכרז|מכרזים|רכש|קולות קוראים|tender", re.I)
LINK_BAD = re.compile(r"דרוש|משרות|כוח אדם|כח אדם|תוצאות|פרוטוקול|ארכיון|זוכ|פטור", re.I)


def candidates(page):
    links = page.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => ({
        text: (a.innerText || a.getAttribute('aria-label') || a.title || '').replace(/\\s+/g, ' ').trim(),
        href: a.href})).filter(l => l.href.startsWith('http'))""")
    seen, out = set(), []
    for l in links:
        hay = l["text"] + " " + l["href"]
        if (LINK_OK.search(hay) or "tender" in l["href"].lower() or "michraz" in l["href"].lower()) \
                and not LINK_BAD.search(l["text"]) and not l["href"].lower().endswith(".pdf") and l["href"] not in seen:
            seen.add(l["href"])
            out.append(l)
    # prefer links that literally say מכרזים
    out.sort(key=lambda l: (0 if re.search(r"מכרזים", l["text"]) else 1, len(l["text"])))
    return out[:6]


def save(page, folder, n):
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(2500)
    text = page.inner_text("body")
    html = page.content()
    (folder / f"page{n}.txt").write_text(f"URL: {page.url}\nTITLE: {page.title()}\n\n{text[:30000]}", encoding="utf-8")
    (folder / f"page{n}.html").write_text(html[:600000], encoding="utf-8")
    return {"n": n, "url": page.url, "title": page.title(), "text_len": len(text), "html_len": len(html),
            "date_count": len(re.findall(r"\d{1,2}[./]\d{1,2}[./]\d{2,4}", text)),
            "michraz_count": text.count("מכרז")}


def main():
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(locale="he-IL", timezone_id="Asia/Jerusalem", viewport={"width": 1366, "height": 900},
                                  user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"))
        overview = []
        for key, name, urls in MUNIS:
            if ONLY and key not in ONLY:
                continue
            folder = OUT / key
            folder.mkdir(parents=True, exist_ok=True)
            summary = {"key": key, "name": name, "tried": [], "pages": [], "links": []}
            page = ctx.new_page()
            try:
                home = None
                for u in urls:
                    try:
                        r = page.goto(u, wait_until="domcontentloaded", timeout=45000)
                        summary["tried"].append({"url": u, "status": r.status if r else None})
                        if r and r.status < 400:
                            home = u
                            break
                    except Exception as e:
                        summary["tried"].append({"url": u, "error": str(e)[:200]})
                if home:
                    summary["pages"].append(save(page, folder, 0))
                    links = candidates(page)
                    summary["links"] = links
                    for i, l in enumerate(links[:3], start=1):
                        try:
                            page.goto(l["href"], wait_until="domcontentloaded", timeout=45000)
                            info = save(page, folder, i)
                            info["from_link"] = l["text"]
                            summary["pages"].append(info)
                            # one level deeper: a list page often sits behind a "מכרזים פומביים" link
                            if i == 1:
                                deeper = [d for d in candidates(page) if d["href"] not in {x["href"] for x in links}]
                                summary["deeper_links"] = deeper
                        except Exception as e:
                            summary["pages"].append({"n": i, "url": l["href"], "error": str(e)[:200]})
            except Exception as e:
                summary["error"] = str(e)[:300]
            finally:
                page.close()
            (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
            best = max(summary["pages"], key=lambda x: x.get("michraz_count", 0), default={})
            overview.append({"key": key, "name": name, "home_ok": bool(summary["pages"]),
                             "best_url": best.get("url"), "best_michraz": best.get("michraz_count", 0),
                             "best_dates": best.get("date_count", 0)})
            print(overview[-1], flush=True)
        browser.close()
    (OUT / "overview.json").write_text(json.dumps(overview, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
