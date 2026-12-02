// Municipal tender pages come in two shapes:
//  1. a table (שם המכרז | ... | תאריך סגירה)
//  2. free text / cards, each tender starting with a line like "מכרז פומבי מס' 7/26 ..."
// Returns [{title, href, text, deadline_hint}] in page order.
() => {
  const norm = s => (s || '').replace(/[​-‏﻿]/g, '').replace(/\s+/g, ' ').trim();
  const START = /^(?:\d{1,4}\s*[/\-.]\s*\d{2,4}\s*[-–:]?\s*)?(?:מכרז(?!ים)|קול קורא|קול-קורא|פני(?:י)?ה (?:לקבלת|לקבלן)|בקשה לקבלת הצעות|בקשה להצעת|הזמנה (?:להציע|לקבלת)|RFP|RFI)/;
  const SKIP = /כ"א|כח אדם|כוח אדם|דרוש|משרה|פרוטוקול|תוצאות|זוכ|הבהר|נספח|ביטוח-?\s*מכרז|ארכיון|לחצו כאן|לחץ כאן|חוקי עזר|^מכרזים$|^מכרזים ו/;
  const bad = el => el.closest('nav, header, footer, [role=navigation], [role=banner], [role=contentinfo], .menu, #menu, .breadcrumbs, .breadcrumb, aside');
  const out = [];

  // ---- 1. tables
  const CELL = 'td, th, [role=cell], [role=gridcell], [role=columnheader], [role=rowheader]';
  for (const table of document.querySelectorAll('table, [role=table], [role=grid]')) {
    if (bad(table) || table.parentElement.closest('table, [role=table], [role=grid]')) continue;
    const rows = [...table.querySelectorAll('tr, [role=row]')];
    if (rows.length < 2) continue;
    let hi = rows.findIndex(r => r.querySelector('th, [role=columnheader]'));
    if (hi < 0) hi = 0;
    const head = [...rows[hi].querySelectorAll(CELL)].map(c => norm(c.innerText));
    const ti = head.findIndex(h => /שם|נושא|תיאור|כותרת|מכרז/.test(h) && !/מספר|מס'/.test(h));
    const di = head.findIndex(h => /סגיר|אחרון|הגשה|סיום|תאריך הגשת/.test(h));
    if (ti < 0 || di < 0) continue;
    const ni = head.findIndex(h => /^מס|מספר/.test(h));
    for (const tr of rows.slice(hi + 1)) {
      const cells = [...tr.querySelectorAll(CELL)].filter(c => c.closest('tr, [role=row]') === tr);
      if (cells.length <= Math.max(ti, di)) continue;
      const strip = c => norm(c.innerText).replace(/^[^:]{0,25}:\s*/, '');  // mobile labels "שם המכרז:"
      const title = strip(cells[ti]);
      if (title.length < 6) continue;
      const a = cells[ti].querySelector('a[href]') || tr.querySelector('a[href]');
      out.push({ title, href: a ? a.href : '', text: norm(tr.innerText), deadline_hint: strip(cells[di]),
                 number: ni >= 0 && cells[ni] ? strip(cells[ni]) : '', kind: 'table' });
    }
  }
  if (out.length) return out;

  // ---- 2. text blocks
  const cands = [];
  for (const el of document.querySelectorAll('a, h1, h2, h3, h4, h5, h6, strong, b, p, li, div, span, td')) {
    if (bad(el)) continue;
    const t = norm(el.innerText);
    if (t.length < 12 || t.length > 260 || !START.test(t) || SKIP.test(t)) continue;
    if (!/\d/.test(t) && !/מכרז פומבי|קול קורא/.test(t)) continue;
    cands.push(el);
  }
  // keep the innermost element for each title
  const titles = cands.filter(el => !cands.some(o => o !== el && el.contains(o)));
  const seen = new Set();
  for (let i = 0; i < titles.length; i++) {
    const el = titles[i];
    const title = norm(el.innerText);
    if (seen.has(title)) continue;
    seen.add(title);
    // block = text from this title up to the next title
    const r = document.createRange();
    r.setStartBefore(el);
    if (titles[i + 1]) r.setEndBefore(titles[i + 1]); else r.setEndAfter(el.closest('main, article, #content, .content, #main, .main-content') || document.body);
    const frag = r.cloneContents();
    const div = document.createElement('div');
    div.appendChild(frag);
    const text = norm(div.innerText || div.textContent).slice(0, 2500);
    const a = el.tagName === 'A' ? el : (el.querySelector('a[href]') || el.closest('a[href]') || div.querySelector('a[href]'));
    let href = a ? a.getAttribute('href') : '';
    try { href = href ? new URL(href, location.href).href : ''; } catch (e) { href = ''; }
    out.push({ title: title.slice(0, 300), href, text, deadline_hint: '', number: '', kind: 'block' });
  }
  return out;
}
