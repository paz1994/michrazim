# first run on the Windows runner: 2026-12-02
"""Runs on the self-hosted Windows runner (an Israeli IP), for municipal sites that block foreign IPs.

1. Municipalities in muni_sources.json "local" -> scraped -> docs/data/muni_local.json
2. Municipalities that are blocked but not configured yet -> probed -> probe/<key>/ (summary + text)
Results are committed through the GitHub API, so the machine needs no git.
"""
import base64
import json
import os
import pathlib
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from playwright.sync_api import sync_playwright  # noqa: E402

from muni import load_config, scrape_city  # noqa: E402
import probe  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
IL = timezone(timedelta(hours=2))
REPO = os.environ.get("GITHUB_REPOSITORY", "paz1994/michrazim")
TOKEN = os.environ.get("GITHUB_TOKEN", "")


def put_file(path: str, content: bytes, message: str):
    """Create/update one file in the repo via the contents API."""
    url = f"https://api.github.com/repos/{REPO}/contents/{urllib.request.quote(path)}"
    hdr = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json", "User-Agent": "tenders-bot"}
    sha = None
    try:
        with urllib.request.urlopen(urllib.request.Request(url + "?ref=main", headers=hdr), timeout=30) as r:
            sha = json.loads(r.read())["sha"]
    except Exception:
        pass
    body = {"message": message, "content": base64.b64encode(content).decode(), "branch": "main"}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=hdr, method="PUT")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60):
                return True
        except Exception as e:
            print("put failed", path, e, file=sys.stderr)
            time.sleep(3)
    return False


def main():
    cfg = load_config()
    local = cfg.get("local", [])
    munis = {k: (n, urls) for k, n, urls in json.loads((pathlib.Path(__file__).parent / "munis.json").read_text(encoding="utf-8"))}
    configured = {e[0] for e in cfg.get("auto", [])} | {e[0] for e in local}
    to_probe = [k for k in cfg.get("probe_local", []) if k not in configured]

    tenders, status = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(locale="he-IL", timezone_id="Asia/Jerusalem", viewport={"width": 1366, "height": 900})
        for entry in local:
            key, name, urls = entry[0], entry[1], entry[2]
            city = entry[3] if len(entry) > 3 else None
            is_body = key.startswith("b-")
            page = ctx.new_page()
            t0 = time.time()
            try:
                rows = scrape_city(page, key, name, urls, city=city, kind="גוף" if is_body else "עירייה")
                tenders.extend(rows)
                status.append({"key": "muni-" + key, "name": name if is_body else "עיריית " + name, "ok": True, "found": len(rows),
                               "seconds": round(time.time() - t0, 1), "via": "local"})
            except Exception as e:
                status.append({"key": "muni-" + key, "name": name if is_body else "עיריית " + name, "ok": False, "found": 0,
                               "error": f"{type(e).__name__}: {str(e)[:200]}", "via": "local"})
            finally:
                page.close()
        browser.close()

    now = datetime.now(IL).isoformat(timespec="minutes")
    out = json.dumps({"updated": now, "tenders": tenders, "status": status}, ensure_ascii=False, indent=1)
    put_file("docs/data/muni_local.json", out.encode("utf-8"), f"עיריות מהמחשב {now}")

    if to_probe:
        probe.ONLY = set(to_probe)
        probe.MUNIS = [[k, munis[k][0], munis[k][1]] for k in to_probe if k in munis]
        probe.main()
        for k in to_probe:
            folder = probe.OUT / k
            if not folder.exists():
                continue
            for f in folder.iterdir():
                if f.suffix in (".json", ".txt"):
                    put_file(f"probe/{k}/{f.name}", f.read_bytes(), f"סריקת היכרות {k}")
                elif f.suffix == ".html":  # keep html small: enough for table/link structure
                    put_file(f"probe/{k}/{f.name}", f.read_bytes()[:400000], f"סריקת היכרות {k}")
    print(json.dumps(status, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
