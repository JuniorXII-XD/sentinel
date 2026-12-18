# Browser QA status

This page says exactly what has and has not been checked in a browser. Every row uses one of three labels:

| Label | Meaning |
| --- | --- |
| **ASSERTED** | A Playwright check with a pass/fail condition ran and passed. Repeatable: `scripts/qa/playwright_smoke.js`. |
| **SCREENSHOT ONLY** | The page was loaded and captured, and the author looked at the image. Nothing was asserted, so a regression would not be caught automatically. |
| **NOT TESTED** | Nobody has checked this in a browser. |

## What was run

| Item | Detail |
| --- | --- |
| Date | 18 December 2026 (UTC; the run timestamps are on 18 December) |
| Tool | Playwright with Chromium, scripted, against the built frontend served by FastAPI |
| Data | Disposable SQLite database, development mode, synthetic demo dataset. The log-ingestion checks also create a throw-away log source and push synthetic live events through the real API (client without cookies), then revoke it |
| Desktop | 1440 × 900, admin and analyst accounts |
| Mobile | Playwright's *iPhone 13* device emulation (390 × 664 viewport, touch events emulated). **Not a physical device and not Safari.** |
| Result | 38 of 38 checks passed (29 original + 8 log-ingestion + 1 analyst check). One check failed on the first run because the test was too loose (it matched a paragraph that mentions "log sources" for every role); the page was correct, the selector was tightened and the full script re-run. Raw output: [evidence/latest-playwright-smoke.txt](evidence/latest-playwright-smoke.txt) |
| Earlier manual look (v1.0, 17 Nov 2026) | Desktop Login screen only, at 1363 × 936 |

Screenshots of every desktop page after sign-in and of the mobile Overview are in [screenshots/](screenshots). They are real captures of the running app.

## Status by checklist item

| Check | Desktop | Mobile | Notes |
| --- | --- | --- | --- |
| Login: keyboard navigation, show-password toggle | NOT TESTED | NOT TESTED | The script fills the form and clicks the button; it never tabs through it or uses the toggle |
| Login: failed attempt feedback | ASSERTED | NOT TESTED | Wrong password shows "Invalid username or password" and stays on `/login` |
| Login: readable message after too many attempts (429) | NOT TESTED | NOT TESTED | The 429 response itself is covered by backend tests, not by a browser |
| Overview: live/demo separation | ASSERTED (banner) / SCREENSHOT ONLY (numbers) | SCREENSHOT ONLY | Switching to the demo dataset shows the demo banner. That the numbers match the API for the selected scope was only looked at |
| Page rendering: Overview, Events, Alerts, Analytics, Reports, Settings | ASSERTED | ASSERTED | Each loads with the right heading and has no horizontal overflow. This does not judge how it looks |
| Chart and table readability | SCREENSHOT ONLY | SCREENSHOT ONLY (Overview only) | Other mobile pages were checked for overflow but never captured. Wide-table scrolling inside panels is not asserted |
| Mobile drawer | n/a | ASSERTED (emulated) | Menu tap opens it, choosing a link navigates and closes it, tapping the overlay closes it |
| Log sources (admin): create, key shown, event pushed with the key appears in Live events labelled `via <source>`, duplicate and malformed events handled, key gone after "I saved it" and reload, revoke stops the key | ASSERTED | NOT TESTED | The pushed events are sent by a cookie-less API client, not through the page. The Settings page on mobile was only checked for overflow |
| Log sources: panel hidden from analyst, management API returns 403 | ASSERTED | NOT TESTED | |
| Log sources: Copy button, cancelling the Revoke confirmation, 50-source limit, error messages in the form | NOT TESTED | NOT TESTED | Backend tests cover the 50-source limit and duplicate-name 409; nobody has seen those messages in a browser |
| Log sources panel and source labels: how they look | SCREENSHOT ONLY | NOT TESTED | [events-sources.jpg](screenshots/events-sources.jpg), [settings-log-sources.jpg](screenshots/settings-log-sources.jpg), captured with a test SSH log. The screenshots show only the key prefix, never a full key |
| Event search and filters | NOT TESTED | NOT TESTED | Only the page load is checked. Search, filters, paging, empty and error states are untested in a browser |
| Alert detail: evidence and history shown | ASSERTED | NOT TESTED | |
| Alert note, status change, stale-edit 409 through the UI | NOT TESTED | NOT TESTED | The API behaviour is covered by backend tests and a curl run, and by jsdom tests of the form payload. Nobody has submitted the form in a browser |
| Analyst is read-only | ASSERTED | NOT TESTED | No investigation form is shown to an analyst, and a direct `PATCH` returns 403 |
| CSV / PDF download | ASSERTED (partly) | NOT TESTED | A `.csv` with content and a file starting `%PDF-` are downloaded. Opening the files and checking their contents match the chosen scope and period was not done in the browser |
| Sign out, Back button | ASSERTED | NOT TESTED | Sign out returns to `/login`, the old session is rejected with 401, and Back does not reveal a protected page |
| Expired session (idle or absolute timeout) shown in the UI | NOT TESTED | NOT TESTED | Backend expiry is covered by backend tests |
| Keyboard-only use, visible focus, zoom 200% | NOT TESTED | NOT TESTED | |
| Reduced-motion preference | NOT TESTED | NOT TESTED | |

## Not tested at all

- **Keyboard navigation**: tab order, focus visibility, keyboard operation of menus and selects
- **Touch beyond taps**: scrolling, swiping and pinch-zoom, and any real phone or tablet
- **Accessibility**: screen readers, an automated scan (for example axe), colour contrast, ARIA correctness
- **Other browsers**: Firefox and Safari; only Chromium was used
- **Other viewports**: tablet widths and landscape phones
- **Real-world conditions**: slow or offline networks, long lists and very large datasets, printing

## Re-running the automated part

```bash
# Disposable server first: development mode, DEMO_ENABLED=true, an admin and an analyst account,
# TRUSTED_ORIGINS containing BASE_URL, and frontend/dist built (npm run build).
npm i --no-save playwright && npx playwright install chromium
BASE_URL=http://127.0.0.1:8000 ADMIN_USER=admin ADMIN_PASSWORD=... \
ANALYST_USER=ana ANALYST_PASSWORD=... node scripts/qa/playwright_smoke.js
```

Use synthetic data only. The script signs in, seeds demo data and exports reports, so never point it at a database with real events.
