# מכרזי קבלנים

אתר שאוסף כל בוקר מכרזים פתוחים מגופים ציבוריים (חדרה–גדרה) ומציג אותם במקום אחד.

- `scraper/` – הסורק (Python + Playwright). רץ אוטומטית ב-GitHub Actions כל בוקר.
- `docs/` – האתר (GitHub Pages). הנתונים ב-`docs/data/`.
- `docs/data/status.json` – מה עבד ומה נכשל בכל ריצה.

הרצה ידנית: לשונית Actions ← "איסוף מכרזים יומי" ← Run workflow.
