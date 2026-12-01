// mr.gov.il (מערכת המכרזים הממשלתית) — runs inside the search-results page.
// Fetches every results page of the given base URL and returns parsed rows.
async (base) => {
  const out = [];
  for (let p = 0; p < 60; p++) {
    const res = await fetch(base + '&page=' + p, { credentials: 'include' });
    if (!res.ok) break;
    const d = new DOMParser().parseFromString(await res.text(), 'text/html');
    const rows = [...d.querySelectorAll('.result-container .details-main-wrapper')];
    if (!rows.length) break;
    for (const e of rows) {
      const t = e.textContent.replace(/\s+/g, ' ');
      const g = re => ((t.match(re) || [])[1] || '').trim();
      const a = e.querySelector('a[href*="/p/"]');
      out.push({
        title: (e.querySelector('h2') || {}).textContent?.replace(/\s+/g, ' ').trim() || '',
        type: (e.querySelector('h3') || {}).textContent?.trim() || '',
        publisher: g(/שם המפרסם:\s*(.+?)\s*מס' פרסום/),
        id: g(/מס' פרסום:\s*(\d+)/),
        status: g(/סטטוס:\s*(\S+(?: מועד הגשה)?)/),
        number: g(/מס׳ הליך:\s*(.+?)\s*\|/),
        published: g(/תאריך פרסום:\s*([\d/]+)/),
        deadline: g(/מועד אחרון להגשה:\s*([\d/]+(?: [\d:]+)?)/),
        url: a ? new URL(a.getAttribute('href'), location.origin).href : '',
      });
    }
    if (rows.length < 20) break;
  }
  return out;
}
