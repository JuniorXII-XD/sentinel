# SENTINEL

🇬🇧 English · 🇹🇭 [ภาษาไทย](README.th.md)

**A small security-monitoring dashboard for login activity.** It records sign-in events, flags suspicious patterns (like someone guessing passwords), and gives analysts a place to investigate and report on them.

Built with FastAPI (Python) and React (TypeScript). Version 1.1.0 (adds log ingestion on top of 1.0.1).

![SENTINEL login screen](docs/screenshots/login-desktop.jpg)

*The login screen, captured from the running app.*

## What it does, in plain words

Think of it as a security camera for a sign-in system:

1. **Events**: every login, failed login, logout, permission change and similar action is written down, whether it happens in SENTINEL itself or is sent in by another system (for example an SSH server).
2. **Rules**: after each new event, five built-in detection rules check for suspicious patterns, for example 5 failed logins from one address within a minute.
3. **Alerts**: when a rule matches, an alert is created with the events that triggered it as evidence.
4. **Investigation**: an admin opens the alert, adds a note, and moves it through `open → investigating → resolved`. Every change is kept in a history.
5. **Reports**: summaries can be downloaded as CSV or PDF.

An alert means "this looks suspicious, please check". It does not prove an attack happened.

## Where events come from

In `live` mode SENTINEL analyzes two sources:

- **Its own sign-in system** (its users logging in, out, changing permissions).
- **Other systems**, through the log ingestion API: an admin creates a *log source*, gets an API key, and the other system (or the bundled `scripts/forward_logs.py`) posts events to `POST /api/ingest/events`. See [Send logs from another system](#send-logs-from-another-system).

A separate `demo` mode contains synthetic data so you can explore every feature without real activity.

## Features

- 5 detection rules: brute force, password spraying, distributed failure cluster, an authenticated non-admin user calling an admin-only endpoint, login outside working hours ([details](docs/DETECTION_RULES.md))
- Dashboard pages: Overview, Security events, Threat alerts (with detail view), Analytics, Reports, Settings
- Log ingestion API with per-source API keys (hashed at rest), batch upload, duplicate protection and a sample forwarder for SSH logs ([details](docs/API.md#log-ingestion))
- Two roles: `admin` (can change things) and `analyst` (read-only)
- Alert notes and history, with protection against two people editing the same alert at once
- CSV and PDF export (CSV is protected against spreadsheet formula injection)
- Security basics built in: Argon2id password hashing, hashed session tokens, CSRF protection, rate limiting, strict Content-Security-Policy ([details](docs/SECURITY.md))

## Screenshots

All screenshots use the built-in synthetic **demo dataset** (no real events).

| | |
| --- | --- |
| ![Overview](docs/screenshots/overview-desktop.jpg) **Overview** | ![Alert queue](docs/screenshots/alerts-desktop.jpg) **Alert queue** |
| ![Alert detail](docs/screenshots/alert-detail-desktop.jpg) **Alert evidence and history** | ![Reports](docs/screenshots/reports-desktop.jpg) **Reports** |

Log ingestion (live data from a test SSH log, not the demo dataset): [events with their source](docs/screenshots/events-sources.jpg) · [log sources in Settings](docs/screenshots/settings-log-sources.jpg)

More: [events](docs/screenshots/events-desktop.jpg) · [analytics](docs/screenshots/analytics-desktop.jpg) · [settings](docs/screenshots/settings-desktop.jpg) · [mobile overview](docs/screenshots/overview-mobile.jpg)

## Tech stack

| Part | Technology |
| --- | --- |
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 |
| Database | SQLite (default) or PostgreSQL |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, Recharts |
| Tests | pytest, Vitest |
| Packaging | Multi-stage Dockerfile and `compose.yaml` |

## Quick start

### Option 1: Docker

```bash
docker compose up --build -d
docker compose exec sentinel python -m app.cli create-user --username admin --role admin
```

You will be asked for a password (at least 12 characters). Then open <http://127.0.0.1:8000> and sign in.

> **Docker status: prepared configuration, not yet verified.** The `Dockerfile` and `compose.yaml` have never been built or run in a Docker environment (the base images could not be downloaded where this was attempted, see [evidence](docs/evidence/latest-docker-attempt.txt)). The same steps run directly on a machine (Option 2) are the verified path.

### Option 2: Run locally

Requires Python 3.12+ and Node 22+.

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
python -m app.cli create-user --username admin --role admin

# Frontend (built once; FastAPI serves it)
cd ../frontend
npm ci
npm run build

# Start the server from the project root
cd ..
python scripts/serve.py        # http://127.0.0.1:8000
```

> The five detection rules are installed automatically the first time the app starts. You only need `create-user` to make your first account.

### Try it with demo data

In `backend/.env` set `DEMO_ENABLED=true` (development only), then:

```bash
cd backend
python -m app.cli seed-demo --username admin
```

Switch the scope to **demo** in the UI to see 7 days of synthetic activity with alerts from all five rules.

## Send logs from another system

1. Create a log source and copy its API key. It is shown **once**. Either use **Settings → Log sources** (admin) or:

   ```bash
   cd backend && python -m app.cli create-ingest-source --name ssh-prod
   ```

2. Send events with the bundled forwarder (Python standard library only; the key is read from the environment, never from the command line):

   ```bash
   export SENTINEL_INGEST_KEY=snt_...
   journalctl -u ssh -o short-iso-precise --since "-1h" \
     | python scripts/forward_logs.py --url http://127.0.0.1:8000 --format sshd
   ```

   Add `--dry-run` to see what would be sent. Or call the API directly (examples in [docs/API.md](docs/API.md#log-ingestion)).

3. Open **Security events** (Live) to see the events labelled `via ssh-prod`; the detection rules run on them like on any other event.

What to know first: SENTINEL **trusts the IP address and timestamp the sender reports**, so treat each key like a password and use one key per system. Events can be re-sent safely (duplicates are detected). There is no retention policy and no key rotation yet. Details: [docs/SECURITY.md](docs/SECURITY.md).

## Tests

```bash
cd backend  && python -m pytest -q        # 137 tests
cd frontend && npm test && npm run build  # 13 tests + type check + build
```

Browser smoke test (38 checks, needs Playwright and a disposable server, see the header of the script):

```bash
node scripts/qa/playwright_smoke.js
```

## Project layout

```
backend/    FastAPI app (app/), database migrations (migrations/), tests (tests/)
frontend/   React app (src/pages/ has one file per screen), tests (tests/)
scripts/    serve.py (run the app), forward_logs.py (send logs to SENTINEL), generate_report_samples.py, qa/ (browser smoke test)
docs/       documentation, test evidence, sample reports
demo/       sample event list (not used by the code)
Dockerfile, compose.yaml
```

## What I learned

SENTINEL started as a project to understand how security-monitoring systems work. While building it, I learned that detecting suspicious activity is only one part of the problem. Authentication, session management, access control, evidence collection, and making different parts of a system work together are just as important.

Some things did not work the way I expected. A few problems came from implementation mistakes, while others came from design decisions that needed another look. I used AI-assisted development in parts of the process, but I still had to inspect the code, understand its behaviour, test the changes, and decide what to improve.

There is still more I want to explore, especially external log ingestion, detection accuracy, and deployment in an environment closer to real-world use.

## Documentation

The detailed documents are written in **Thai**. Code, API paths and commands inside them are in English.

| File | Contents |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system fits together, data model |
| [docs/API.md](docs/API.md) | Every endpoint with curl examples |
| [docs/DETECTION_RULES.md](docs/DETECTION_RULES.md) | Exact conditions of each rule |
| [docs/SECURITY.md](docs/SECURITY.md) | Protections in place, and what is *not* covered |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Configuration, CLI, migrations, production deployment |
| [docs/MANUAL_QA.md](docs/MANUAL_QA.md) | Exactly what was and was not checked in a browser |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Planned work and what is still missing from log ingestion |
| [docs/PHASE_LOG.md](docs/PHASE_LOG.md) | Development history |
| [docs/evidence/](docs/evidence) | Raw test output: latest run (137 backend, 13 frontend, 38 browser checks) and earlier releases. Start with its README |
| [docs/sample-reports/](docs/sample-reports) | Real CSV/PDF reports generated from demo data |

## Known limitations

- Log ingestion trusts the source IP and timestamp reported by the sender, has no retention policy or key rotation, and does not re-check earlier events when a late one arrives in a later request ([roadmap](docs/ROADMAP.md))
- No built-in MFA
- Not yet verified: Docker build, PostgreSQL, load testing and independent penetration testing
- Browser testing is partial: a scripted Chromium smoke test passes, but keyboard navigation, accessibility, real touch devices and other browsers are untested ([details](docs/MANUAL_QA.md))
- Behind a reverse proxy, SENTINEL sees the proxy's IP address (it deliberately ignores `X-Forwarded-For`). See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#อยู่หลัง-reverse-proxy)
- No license file is included yet; add one before sharing the code publicly
