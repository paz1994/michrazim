"""Diagnosis mode for the Windows runner: for each candidate URL in diag_urls.json, save what the
generic engine sees (raw rows, parsed items, tender-like links, page text) to diag/<key>.json.
Lets us fix URLs/parsers offline without visiting each site by hand."""
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from playwright.sync_api import sync_playwright  # noqa: E402

from muni import MUNI_JS, parse_items  # noqa: E402
from local import put_file  # noqa: E402

HERE = pathlib.Path(__file__).parent
LINKS_JS = """() => {
  const rx = /מכרז|מכרזים|bid|tender|michraz|auction|רכש|התקשרו|ספקים|הצעות/i;
  const out = [], seen = new Set();
  for (const a of document.querySelectorAll('a[href]')) {
    const t = (a.innerText || a.title || '').replace(/\\s+/g, ' ').trim().slice(0, 120);
    const h = a.href;
    if (!h.startsWith('http') || seen.has(h)) continue;
    if (rx.test(t) || rx.test(decodeURIComponent(h))) { seen.add(h); out.push([t, h]); }
  }
  return out.slice(0, 200);
}"""


def visit(page, url):
    r = {"url": url}
    t0 = time.time()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        r["status"] = resp.status if resp else None
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(2000)
        r["final"] = page.url
        r["title"] = page.title()
        rows = page.evaluate(MUNI_JS)
        r["raw_rows"] = len(rows)
        r["raw_sample"] = [{k: (v[:300] if isinstance(v, str) else v) for k, v in x.items()} for x in rows[:12]]
        items = parse_items(rows, page.url)
        r["items"] = [{k: v for k, v in i.items() if k != "_text"} for i in items[:40]]
        r["n_items"] = len(items)
        r["links"] = page.evaluate(LINKS_JS)
        r["all_links"] = page.evaluate("() => [...document.querySelectorAll('a[href]')].map(a => [(a.innerText||a.title||'').replace(/\\s+/g,' ').trim().slice(0,80), a.href]).filter(x => x[1].startsWith('http')).slice(0, 400)")
        r["frames"] = [f.url for f in page.frames][:10]
        r["text"] = page.evaluate("() => document.body ? document.body.innerText : ''")[:15000]
    except Exception as e:
        r["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    r["seconds"] = round(time.time() - t0, 1)
    return r


def main():
    cfg = json.loads((HERE / "diag_urls.json").read_text(encoding="utf-8"))
    if not cfg:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(locale="he-IL", timezone_id="Asia/Jerusalem", viewport={"width": 1366, "height": 900},
                                  user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
        summary = {}
        for key, urls in cfg.items():
            res = []
            for u in urls:
                page = ctx.new_page()
                try:
                    res.append(visit(page, u))
                finally:
                    page.close()
            summary[key] = [{"url": x["url"], "status": x.get("status"), "rows": x.get("raw_rows"), "items": x.get("n_items"),
                             "links": len(x.get("links", [])), "error": x.get("error")} for x in res]
            put_file(f"diag/{key}.json", json.dumps(res, ensure_ascii=False, indent=1).encode("utf-8"), f"אבחון {key}")
            print(key, json.dumps(summary[key], ensure_ascii=False))
        browser.close()
    put_file("diag/_summary.json", json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8"), "אבחון – סיכום")


if __name__ == "__main__":
    main()
