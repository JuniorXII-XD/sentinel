# Evidence index

Raw outputs that back the claims in the documentation. Two generations exist; do not mix their numbers.

## Latest run — 18 December 2026 (project as in the current repository: version 1.1.0: 1.0.1 plus startup rule seeding plus log ingestion)

| File | What it shows | Result |
| --- | --- | --- |
| `latest-backend-tests.txt`, `latest-pytest.xml` | `python -m pytest` | **137 passed**, 1 dependency warning |
| `latest-frontend-tests.txt` | `npm test` (Vitest + jsdom) | **13 passed** |
| `latest-frontend-build.txt` | `npm run build` (tsc + Vite) | passed |
| `latest-migration-check.txt` | `alembic upgrade head` then `alembic check` | no new operations detected |
| `latest-playwright-smoke.txt` | `scripts/qa/playwright_smoke.js` in Chromium (desktop, analyst, emulated mobile) | **38/38 checks passed** (includes log-ingestion checks) |
| `latest-migration-0004-upgrade.txt` | migration 0004 applied to a populated SQLite database | rows kept, integrity checks ok, downgrade refused |
| `latest-ingestion-live-run.txt` | forwarder and API against a running server (transcribed terminal output) | see file |
| `latest-docker-attempt.txt` | attempt to build the Docker image | **not verified** (base image could not be downloaded) |

The ingestion work was tested on SQLite only. Not re-run for the latest generation: `npm audit` and `pip-audit`. The audit files below are from v1.0.

## Earlier generations (kept as history)

| Files | Describes |
| --- | --- |
| `TEST_REPORT_v1.0.md`, `standard-tests.txt`, `pytest.xml`, `frontend-tests.txt`, `frontend-build.txt`, `migration-check.txt`, `npm-audit.json`, `python-audit.json`, `release-manifest.sha256`, `starter-*` | Release v1.0 (17 November 2026): 50 backend and 7 frontend tests |
| `review-*` | Review patch 1.0.1 (18 November 2026): 74 backend and 8 frontend tests |

## What none of this proves

Real-device or keyboard/screen-reader behaviour, PostgreSQL, Docker, load handling, and independent security testing. See [../MANUAL_QA.md](../MANUAL_QA.md) and [../ROADMAP.md](../ROADMAP.md).
