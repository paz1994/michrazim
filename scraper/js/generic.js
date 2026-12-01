// Generic tender extractor: runs inside the page (Playwright page.evaluate or a browser console).
// Finds blocks that look like a single tender (a heading/link mentioning מכרז, plus dates nearby)
// and returns [{title, url, number, dates[], deadline, text}].
() => {
  const DATE = /(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})/g;
  const TENDER_WORD = /מכרז|קול קורא|בקשה להצעת|הזמנה להציע|RFP|פנייה לקבלת הצעות/;
  const SKIP = /דרוש|משרה|משרות|כוח אדם|מכרזי כ"א|מכרזי כח אדם|פרוטוקול|תוצאות|זוכה|ארכיון|חוקי עזר/;
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const parseDates = s => {
    const out = [];
    for (const m of s.matchAll(DATE)) {
      let [_, d, mo, y] = m; d = +d; mo = +mo; y = +y;
      if (y < 100) y += 2000;
      if (d < 1 || d > 31 || mo < 1 || mo > 12 || y < 2020 || y > 2035) continue;
      out.push(`${y}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`);
    }
    return out;
  };
  const deadlineOf = text => {
    const m = text.match(/(מועד אחרון|הגשת הצעות|הגשה|יש להגיש|עד ליום|עד תאריך|תאריך סיום|תאריך אחרון)[^\d]{0,40}(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})/);
    if (m) return parseDates(m[2])[0] || null;
    const ds = parseDates(text).sort();
    return ds.length ? ds[ds.length - 1] : null;
  };
  const numberOf = text => {
    const m = text.match(/(?:מכרז|קול קורא)[^\d]{0,25}(\d{1,4}\s*[/\-.]\s*\d{2,4})/);
    return m ? m[1].replace(/\s/g, '') : '';
  };
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);

  const anchors = [...document.querySelectorAll('a, h1, h2, h3, h4, h5, td, li')]
    .filter(el => visible(el) && !el.closest('nav, header, footer, [role=navigation], .menu, #menu'))
    .filter(el => {
      const t = norm(el.innerText);
      return t.length >= 12 && t.length <= 400 && TENDER_WORD.test(t) && !SKIP.test(t);
    });

  const seen = new Set();
  const items = [];
  for (const el of anchors) {
    // climb to the smallest container that also holds a date, but stay small
    let box = el, tries = 0;
    while (box && tries < 6 && parseDates(norm(box.innerText)).length === 0) { box = box.parentElement; tries++; }
    if (!box) continue;
    const text = norm(box.innerText);
    if (text.length > 1500) continue;
    const linkEl = el.tagName === 'A' ? el : (el.querySelector('a') || box.querySelector('a[href]'));
    const title = norm((el.tagName === 'A' ? el.innerText : (el.querySelector('a') || el).innerText)).slice(0, 300);
    const key = title + '|' + (linkEl ? linkEl.href : '');
    if (seen.has(key) || seen.has(title)) continue;
    seen.add(key); seen.add(title);
    items.push({
      title,
      url: linkEl && linkEl.href && !linkEl.href.startsWith('javascript') ? linkEl.href : location.href,
      number: numberOf(text) || numberOf(title),
      dates: parseDates(text),
      deadline: deadlineOf(text),
      text: text.slice(0, 600),
    });
  }
  // drop items that are strict sub-strings of a bigger item's text with same link (nested matches)
  return items.filter((it, i) => !items.some((o, j) => j !== i && o.url === it.url && o.title.length > it.title.length && o.title.includes(it.title)));
}
