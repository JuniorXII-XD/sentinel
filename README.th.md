# SENTINEL

🇬🇧 [English](README.md) · 🇹🇭 ภาษาไทย

แดชบอร์ดตรวจจับพฤติกรรมน่าสงสัยด้านการยืนยันตัวตน (authentication) พร้อมระบบ alert, สอบสวน (investigation) และรายงาน สร้างด้วย FastAPI + React

> **สถานะ:** v1.1.0 · พัฒนาและทดสอบใน Local Environment ตามขอบเขตที่ระบุไว้ ยังไม่ได้ยืนยันการ deploy ด้วย Docker หรือ PostgreSQL ดูข้อจำกัดในหัวข้อ [ข้อจำกัดที่ควรรู้](#ข้อจำกัดที่ควรรู้)

## SENTINEL ทำอะไร (อธิบายแบบสั้น ๆ)

ลองนึกถึงกล้องวงจรปิดของระบบ login: ทุกครั้งที่มีคน login ผิดหลายรอบ หรือผู้ใช้ที่ login แล้วแต่ไม่มีสิทธิ์ admin พยายามเรียก endpoint ของผู้ดูแล SENTINEL จะจดไว้ และในกรณีที่เข้าเงื่อนไข detection rule ก็จะแจ้งเตือนให้คนดูแลมาตรวจสอบ พร้อมโชว์หลักฐานว่าเกิดอะไรขึ้นบ้าง

### รายละเอียด

SENTINEL เก็บ **security event** (login สำเร็จ/ล้มเหลว, logout, การเข้าถึงที่ไม่ได้รับอนุญาต, การเปลี่ยนสิทธิ์ ฯลฯ) แล้วรัน **detection rule** 5 ข้อทุกครั้งที่มี event ใหม่ เมื่อเข้าเงื่อนไขจะสร้าง **alert** พร้อมหลักฐาน (evidence) ให้ analyst เปิดดู เปลี่ยนสถานะ จดโน้ต และ export รายงานเป็น CSV/PDF ได้

event ในโหมด `live` มาได้สองทาง: จาก **การ login/ใช้งาน SENTINEL เอง** และจาก **ระบบอื่นที่ส่งเข้ามาทาง log ingestion API** (admin สร้าง log source ได้ API key แล้วระบบอื่นหรือสคริปต์ `scripts/forward_logs.py` ส่ง event มาที่ `POST /api/ingest/events`) ดูวิธีใช้ที่ [ส่ง log จากระบบอื่นเข้ามา](#ส่ง-log-จากระบบอื่นเข้ามา) ส่วนข้อมูลจำลองสำหรับลองเล่นมีในโหมด `demo` (เปิดได้เฉพาะ development) รายละเอียดดูที่ [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## ภาพหน้าจอ

ทุกภาพใช้ชุดข้อมูลจำลอง **demo** ที่มากับระบบ (ไม่มี event จริง)

| | |
| --- | --- |
| ![Overview](docs/screenshots/overview-desktop.jpg) **ภาพรวม** | ![Alert queue](docs/screenshots/alerts-desktop.jpg) **คิว alert** |
| ![Alert detail](docs/screenshots/alert-detail-desktop.jpg) **หลักฐานและประวัติของ alert** | ![Reports](docs/screenshots/reports-desktop.jpg) **รายงาน** |

ภาพ log ingestion (ข้อมูล live จาก log SSH ทดสอบ ไม่ใช่ชุด demo): [events ที่แสดงแหล่งที่มา](docs/screenshots/events-sources.jpg) · [Log sources ใน Settings](docs/screenshots/settings-log-sources.jpg)

ภาพอื่น ๆ: [events](docs/screenshots/events-desktop.jpg) · [analytics](docs/screenshots/analytics-desktop.jpg) · [settings](docs/screenshots/settings-desktop.jpg) · [overview บนมือถือ](docs/screenshots/overview-mobile.jpg)

## ฟีเจอร์หลัก

- Detection rule 5 ข้อ (brute force, password spraying, failure cluster, ผู้ใช้ที่ login แล้วแต่ไม่มีสิทธิ์ admin พยายามเรียก endpoint ของ admin, login นอกเวลางาน) เปิด/ปิดได้ ดู [docs/DETECTION_RULES.md](docs/DETECTION_RULES.md)
- Dashboard 6 หน้า: Overview, Security events, Threat alerts (+ รายละเอียด alert), Analytics, Reports, Settings
- Workflow ของ alert: `open → investigating → resolved` มี history และโน้ตทุกครั้ง กัน 2 คนแก้พร้อมกันด้วย optimistic concurrency
- Log ingestion API: key แยกต่อระบบต้นทาง (เก็บเป็น hash), ส่งเป็น batch, กัน event ซ้ำ, มีสคริปต์ตัวอย่างสำหรับ log ของ SSH ดู [docs/API.md](docs/API.md#log-ingestion)
- Role 2 แบบ: `admin` (แก้ได้) และ `analyst` (อ่านอย่างเดียว)
- Export รายงาน CSV (กัน formula injection) และ PDF
- แยกข้อมูล `live` / `demo` ออกจากกันทั้งตอน query และตอนตรวจจับ
- มีมาตรการความปลอดภัยหลายชั้น เช่น Argon2id, session cookie แบบ hashed, CSRF token, Origin check, rate limit บน DB, CSP และการจำกัดขนาด request body ดู [docs/SECURITY.md](docs/SECURITY.md)

## Tech stack

| ส่วน | เทคโนโลยี |
| --- | --- |
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, argon2-cffi, ReportLab |
| Database | SQLite (ค่าเริ่มต้น) หรือ PostgreSQL |
| Frontend | React 19, TypeScript, Vite 7, Tailwind CSS 4, React Router 7, Recharts |
| Test | pytest, Vitest + Testing Library |
| Deploy | Dockerfile แบบ multi-stage + `compose.yaml` |

## เริ่มใช้งานเร็ว ๆ

### วิธีที่ 1: Docker

```bash
docker compose up --build -d
docker compose exec sentinel python -m app.cli create-user --username admin --role admin
```

คำสั่งที่สองจะถามรหัสผ่าน (อย่างน้อย 12 ตัวอักษร) จากนั้นเปิด <http://127.0.0.1:8000> แล้ว login ได้เลย ฐานข้อมูลเก็บใน volume `sentinel-data`

> **สถานะ Docker: เป็นการตั้งค่าที่เตรียมไว้ แต่ยังไม่ผ่านการทดสอบ** `Dockerfile` และ `compose.yaml` ยังไม่เคยถูก build หรือรันใน Docker จริง (ตอนลอง ดึง base image ไม่ได้ ดู[หลักฐาน](docs/evidence/latest-docker-attempt.txt)) วิธีที่ผ่านการยืนยันแล้วคือวิธีที่ 2 ซึ่งรันขั้นตอนเดียวกันบนเครื่องโดยตรง

### วิธีที่ 2: รันบนเครื่อง

ต้องมี Python 3.12+ และ Node 22+

```bash
# 1) Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
python -m app.cli create-user --username admin --role admin

# 2) Frontend (build ให้ FastAPI เสิร์ฟ)
cd ../frontend
npm ci
npm run build

# 3) รันเซิร์ฟเวอร์ (จาก root ของโปรเจกต์)
cd ..
python scripts/serve.py          # http://127.0.0.1:8000
```

ถ้าจะแก้ UI แบบ hot reload ให้เปิด backend ค้างไว้ แล้วรัน `npm run dev` ใน `frontend/` เปิดที่ <http://localhost:5173> (Vite proxy `/api` ไป port 8000 ให้)

> detection rule ทั้ง 5 ข้อจะถูกติดตั้งให้อัตโนมัติตอนแอปเริ่มทำงานครั้งแรก คำสั่ง `create-user` ใช้แค่สร้างบัญชีแรกเท่านั้น

### ลองเล่นด้วยข้อมูลจำลอง

ตั้ง `DEMO_ENABLED=true` ใน `backend/.env` (ได้เฉพาะ `ENVIRONMENT=development`) แล้วรัน

```bash
cd backend
python -m app.cli seed-demo --username admin
```

หรือกดปุ่ม seed ในหน้า Settings จากนั้นสลับ scope เป็น `demo` ที่ UI จะเห็นข้อมูล 7 วัน พร้อม alert ครบทั้ง 5 rule

## ตั้งค่า (environment variables)

อ่านจาก environment หรือไฟล์ `backend/.env`

| ตัวแปร | ค่าเริ่มต้น | ความหมาย |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `development` / `test` / `production` |
| `DATABASE_URL` | `sqlite:///./sentinel.db` | เช่น `postgresql+psycopg://USER:PASS@host:5432/sentinel` |
| `TRUSTED_ORIGINS` | localhost:5173, 127.0.0.1:5173, 127.0.0.1:8000 | JSON list ของ origin ที่ยอมรับ (ไม่มี `/` ท้าย, ห้าม `*`) |
| `ALLOWED_HOSTS` | `["localhost","127.0.0.1"]` | JSON list ของ hostname ที่ยอมรับ (ห้าม `*`) |
| `COOKIE_SECURE` | `false` | `true` จะใช้ cookie `__Host-sentinel` และส่ง HSTS |
| `DEMO_ENABLED` | `false` | เปิด endpoint/ข้อมูล demo (development เท่านั้น) |
| `SESSION_HOURS` | `8` | อายุ session สูงสุด (1–24) |
| `IDLE_MINUTES` | `30` | ไม่ใช้งานนานเท่านี้ session หมดอายุ (1–120) |
| `TIMEZONE` | `Asia/Bangkok` | เขตเวลาที่ใช้ตัดสิน "เวลางาน" |
| `WORK_START` / `WORK_END` | `7` / `22` | ชั่วโมงทำงาน (0–24) ใช้กับ rule AUTH-004 |
| `INGEST_MAX_BATCH` | `100` | จำนวน event สูงสุดต่อ request ของ log ingestion (1–500) |
| `INGEST_MAX_AGE_DAYS` | `7` | ไม่รับ event ที่เก่ากว่านี้ (1–90) |
| `INGEST_REQUESTS_PER_MINUTE` | `60` | จำนวน request ต่อนาทีต่อ API key (1–6000) |

โหมด `production` จะไม่ยอมเริ่มระบบถ้า `COOKIE_SECURE` ไม่เป็น `true`, origin ไม่ใช่ `https://`, เปิด demo, หรือไม่ได้ตั้ง `ALLOWED_HOSTS` เอง ดู [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)

## โครงสร้างโปรเจกต์

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, middleware, security headers, เสิร์ฟ SPA
│   │   ├── config.py          # Settings + กฎ validate ตาม environment
│   │   ├── models.py          # ตาราง SQLAlchemy
│   │   ├── routers/           # auth, monitor, settings, reports, demo, ingest
│   │   ├── services/          # detection, events, queries, demo
│   │   ├── security.py        # Argon2id, rate limit
│   │   ├── dependencies.py    # session auth, CSRF, role guard
│   │   └── cli.py             # create-user / reset-password / seed-demo / cleanup / create-ingest-source / revoke-ingest-source
│   ├── migrations/            # Alembic (0001–0004)
│   └── tests/                 # pytest
├── frontend/
│   ├── src/pages/             # Overview, Events, Alerts, AlertDetail, Analytics, Reports, Settings, Login
│   └── tests/                 # Vitest
├── scripts/                   # serve.py, generate_report_samples.py, forward_logs.py (ส่ง log เข้า SENTINEL), qa/playwright_smoke.js
├── docs/                      # เอกสาร + หลักฐานการทดสอบ + ตัวอย่างรายงาน
├── Dockerfile
└── compose.yaml
```

## ส่ง log จากระบบอื่นเข้ามา

1. สร้าง log source แล้วเก็บ API key ไว้ ระบบแสดงให้เห็น **ครั้งเดียว** ทำได้จากหน้า **Settings → Log sources** (admin) หรือ

   ```bash
   cd backend && python -m app.cli create-ingest-source --name ssh-prod
   ```

2. ส่ง event ด้วยสคริปต์ที่ให้มา (ใช้ Python มาตรฐานอย่างเดียว อ่าน key จาก environment เท่านั้น ไม่รับทาง argument)

   ```bash
   export SENTINEL_INGEST_KEY=snt_...
   journalctl -u ssh -o short-iso-precise --since "-1h" \
     | python scripts/forward_logs.py --url http://127.0.0.1:8000 --format sshd
   ```

   ใส่ `--dry-run` เพื่อดูว่าจะส่งอะไรก่อนส่งจริง หรือเรียก API ตรง ๆ ตามตัวอย่างใน [docs/API.md](docs/API.md#log-ingestion)

3. เปิดหน้า **Security events** (Live) จะเห็น event ที่มีป้าย `via ssh-prod` และ rule ตรวจจับทำงานกับ event เหล่านี้เหมือน event อื่น

ข้อควรรู้ก่อนใช้: SENTINEL **เชื่อ IP และเวลาที่ผู้ส่งบอกมา** จึงควรเก็บ key เหมือนรหัสผ่านและใช้ key แยกต่อระบบ ส่ง event ซ้ำได้อย่างปลอดภัย (ตรวจจับซ้ำให้) ยังไม่มีนโยบายลบ event เก่าและยังไม่มี key rotation รายละเอียดใน [docs/SECURITY.md](docs/SECURITY.md)

## ทดสอบ

```bash
cd backend  && python -m pytest -q       # backend
cd frontend && npm test && npm run build # frontend + type check
```

## สิ่งที่ได้เรียนรู้จากโปรเจกต์นี้

SENTINEL เริ่มจากความอยากเข้าใจว่าระบบ security monitoring ทำงานอย่างไร ระหว่างพัฒนาผมได้เรียนรู้ว่าการตรวจจับพฤติกรรมที่น่าสงสัยเป็นเพียงส่วนหนึ่งเท่านั้น ยังมีเรื่อง authentication, การจัดการ session, การกำหนดสิทธิ์, การเก็บหลักฐาน และการทำให้แต่ละส่วนทำงานร่วมกัน

ระหว่างทางมีหลายอย่างที่ไม่เป็นไปตามที่คิด บางปัญหาเกิดจากการเขียนโค้ด บางปัญหาเกิดจากการตัดสินใจด้านการออกแบบที่ต้องกลับมาทบทวน ผมใช้ AI ช่วยในบางขั้นตอนของการพัฒนา แต่ยังต้องตรวจโค้ด ทำความเข้าใจพฤติกรรม ทดสอบผลลัพธ์ และตัดสินใจเองว่าจะปรับปรุงอะไรต่อ

ยังมีเรื่องที่อยากศึกษาเพิ่ม โดยเฉพาะการรับ log จากระบบภายนอก ความแม่นยำของ detection และการนำระบบไปใช้งานใน environment ที่ใกล้เคียงกับการใช้งานจริงมากขึ้น

## เอกสารเพิ่มเติม

| ไฟล์ | เนื้อหา |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | ภาพรวมระบบ, data flow, โมเดลข้อมูล |
| [docs/API.md](docs/API.md) | รายการ endpoint ทั้งหมด พร้อมตัวอย่าง |
| [docs/DETECTION_RULES.md](docs/DETECTION_RULES.md) | เงื่อนไขของแต่ละ rule และการ dedup alert |
| [docs/SECURITY.md](docs/SECURITY.md) | มาตรการความปลอดภัยและสิ่งที่ระบบ *ไม่* ทำ |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | ตั้งค่า, migration, CLI, deploy production |
| [docs/MANUAL_QA.md](docs/MANUAL_QA.md) | สถานะการทดสอบบน browser: อะไรผ่านแล้ว อะไรแค่จับภาพ อะไรยังไม่ได้ทดสอบ |
| [docs/ROADMAP.md](docs/ROADMAP.md) | แผนงานที่จะทำต่อ และสิ่งที่ log ingestion ยังขาด |
| [docs/PHASE_LOG.md](docs/PHASE_LOG.md) | บันทึกขั้นตอนพัฒนาและ patch 1.0.1 |
| [docs/schema.sql](docs/schema.sql) | snapshot schema (migration 0004) |
| [docs/evidence/](docs/evidence) | ผลทดสอบดิบ: รอบล่าสุด (backend 137, frontend 13, browser 38 ข้อ) และรอบ release ก่อนหน้า เริ่มอ่านจาก README ในโฟลเดอร์ |

## ข้อจำกัดที่ควรรู้

- Log ingestion เชื่อ IP และเวลาที่ผู้ส่งบอก, ยังไม่มีนโยบายลบ event เก่า, ยังไม่มี key rotation และไม่ย้อนตรวจ event ก่อนหน้าเมื่อมี event ที่มาช้าเข้ามาใน request ถัดไป ([roadmap](docs/ROADMAP.md))
- Alert คือ "สัญญาณน่าสงสัย" ไม่ใช่การยืนยันว่าถูกโจมตี
- ไม่มี MFA ในตัวระบบ
- ยังไม่ได้ยืนยัน: Docker build, PostgreSQL, load test และ penetration test โดยผู้อื่น
- การทดสอบบน browser ทำได้บางส่วน: smoke test ด้วย Chromium ผ่าน แต่ยังไม่ได้ทดสอบ keyboard, accessibility, อุปกรณ์สัมผัสจริง และ browser อื่น ([รายละเอียด](docs/MANUAL_QA.md))
- ถ้าอยู่หลัง reverse proxy ระบบจะเห็น IP ของ proxy (ไม่เชื่อ `X-Forwarded-For` โดยตั้งใจ) ดูวิธีรับมือใน [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#อยู่หลัง-reverse-proxy)
