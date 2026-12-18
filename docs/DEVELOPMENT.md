# คู่มือพัฒนาและ deploy

## สิ่งที่ต้องมี

| เครื่องมือ | เวอร์ชัน |
| --- | --- |
| Python | 3.12+ (Docker image ใช้ 3.12, ทดสอบเพิ่มบน 3.13) |
| Node.js | 22+ (Docker image ใช้ 24) |
| Docker (ไม่บังคับ) | Compose v2 |

## ตั้งค่า environment สำหรับพัฒนา

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt     # ชี้ไป requirements.lock.txt (เวอร์ชันตรึงไว้ รวมตัวทดสอบ)
cp .env.example .env
alembic upgrade head
python -m app.cli create-user --username admin --role admin
```

Frontend:

```bash
cd frontend
npm ci
npm run dev      # Vite ที่ http://localhost:5173, proxy /api → 127.0.0.1:8000
```

รัน backend ได้ 2 แบบ ทั้งคู่ต้องอยู่ใน venv

```bash
cd backend && uvicorn app.main:app --reload     # สะดวกตอนแก้ backend
python scripts/serve.py [--host H] [--port P]   # จาก root; ใช้ BIND_HOST / PORT ได้ด้วย
```

`npm run dev` ที่ root ของโปรเจกต์ก็คือ `scripts/serve.py` (ไม่ใช่ Vite) ส่วน `npm run build` ที่ root จะ build frontend ให้

หลัง build frontend (`frontend/dist`) FastAPI จะเสิร์ฟหน้าเว็บที่ `/` ให้เอง

## CLI

รันจากโฟลเดอร์ `backend/` ด้วย `python -m app.cli <command>`

| คำสั่ง | หน้าที่ |
| --- | --- |
| `create-user --username U --role admin\|analyst` | สร้างบัญชี (ถามรหัสผ่านแบบไม่แสดงตัวอักษร หรืออ่านจาก `SENTINEL_BOOTSTRAP_PASSWORD`) |
| `reset-password --username U` | ตั้งรหัสผ่านใหม่ และเพิกถอน session ทั้งหมดของบัญชีนั้น |
| `seed-demo --username U` | สร้างข้อมูลจำลอง (ต้อง `development` + `DEMO_ENABLED=true` และ U ต้องเป็น admin ที่ active) |
| `cleanup` | ลบ session ที่หมดอายุและตัวนับ rate limit ที่หมดอายุ |
| `create-ingest-source --name N` | สร้าง log source และพิมพ์ API key **ครั้งเดียว** (ดู [API.md](API.md#log-ingestion)) |
| `revoke-ingest-source --name N` | เพิกถอน log source ถาวร key ใช้ไม่ได้ทันที |

รหัสผ่านต้องยาว 12–128 ตัวอักษร ควรตั้ง `cleanup` ให้รันเป็นระยะ (เช่น cron วันละครั้ง)

## ทดสอบ

```bash
# Backend (ใช้ SQLite ชั่วคราวตาม conftest, รัน migration ให้เอง)
cd backend && python -m pytest -q

# Frontend: unit/component test + type check + production build
cd frontend && npm test && npm run build

# ตรวจว่า model กับ migration ตรงกัน
cd backend && alembic check
```

ชุดทดสอบ backend ครอบคลุม authentication, session, CSRF/Origin, สิทธิ์ตาม role, การตรวจจับทั้ง 5 rule, workflow ของ alert, export รายงาน, migration จาก v0.1, log ingestion (`test_ingestion.py`: key, การกันซ้ำ, การตรวจ input, rate limit, ขอบเขตการยกเว้น Origin, การเกิด alert จริง) และสคริปต์ส่ง log (`test_forwarder.py`) ส่วน frontend ทดสอบด้วย jsdom (API client และการโต้ตอบของหน้า investigation/settings) ไม่ใช่ end-to-end บน browser จริง ส่วนการทดสอบบน browser ด้วยมือให้ทำตาม [MANUAL_QA.md](MANUAL_QA.md)

สร้างไฟล์ตัวอย่างรายงานใหม่: `python scripts/generate_report_samples.py` (ใช้ฐานข้อมูลชั่วคราว ไม่แตะข้อมูลจริง)

## ส่ง log เข้า SENTINEL (ingestion)

```bash
cd backend
python -m app.cli create-ingest-source --name ssh-prod     # เก็บ key ที่พิมพ์ออกมาไว้ จะไม่เห็นอีก
export SENTINEL_INGEST_KEY=snt_...
cd .. && python scripts/forward_logs.py --url http://127.0.0.1:8000 --format sshd --dry-run /var/log/auth.log
```

ปรับขีดจำกัดได้ใน `backend/.env`:

| ตัวแปร | ค่าเริ่มต้น | ช่วง |
| --- | --- | --- |
| `INGEST_MAX_BATCH` | `100` | 1–500 event ต่อ request |
| `INGEST_MAX_AGE_DAYS` | `7` | 1–90 ไม่รับ event ที่เก่ากว่านี้ |
| `INGEST_REQUESTS_PER_MINUTE` | `60` | 1–6000 ต่อ API key |

ถ้าเอา SENTINEL ไว้หลัง reverse proxy ให้ proxy ส่ง `Authorization` header ต่อไปด้วย (ปกติจะส่งต่อให้เอง) และเพดานขนาด body ของ proxy ต้องไม่ต่ำกว่าเพดานของ endpoint นี้ ไม่งั้น proxy จะตอบ `413` ก่อนถึงแอป รายละเอียด request/response อยู่ใน [API.md](API.md#log-ingestion)

## Migration

```bash
cd backend
alembic upgrade head                       # อัปเกรด
alembic revision --autogenerate -m "..."   # หลังแก้ models.py
alembic check                              # ตรวจว่าไม่มี diff ค้าง
```

Migration `0004` (log ingestion) เพิ่มตารางและคอลัมน์ใหม่เท่านั้น ไม่แก้ข้อมูลเดิม แต่เป็นแบบไปข้างหน้าอย่างเดียว: `alembic downgrade` จากเวอร์ชันนี้ถูกปฏิเสธโดยตั้งใจ ให้สำรองฐานข้อมูลก่อนอัปเกรดเสมอ

ถ้ามีฐานข้อมูล v0.1 ที่มีข้อมูลอยู่แล้ว ให้สำรองก่อนแล้วรัน `alembic upgrade head` ตามปกติ (migration 0002 ถูกเทสต์การอัปเกรดจากฐานข้อมูล v0.1 ที่มีข้อมูล) ส่วน `alembic stamp 0001` ใช้เฉพาะกรณีที่ยืนยันแล้วว่าฐานข้อมูลเป็น schema v0.1 ตรงตัวและสำรองไว้แล้ว

## Deploy ด้วย Docker

> **สถานะ: การตั้งค่าที่เตรียมไว้ ยังไม่ผ่านการทดสอบบน Docker** ยังไม่เคย build หรือรัน image จริง ส่วนที่ทดสอบแล้วคือขั้นตอนเทียบเท่า (build frontend, ติดตั้ง dependency, `alembic upgrade head`, รัน `uvicorn`) บนเครื่องโดยตรง ไม่ใช่ตัว image ดู [หลักฐาน](evidence/latest-docker-attempt.txt) และ [ROADMAP](ROADMAP.md#7-deployment-verification)

```bash
docker compose up --build -d
docker compose exec sentinel python -m app.cli create-user --username admin --role admin
docker compose logs -f sentinel
```

- Image แบบ multi-stage: build frontend ด้วย Node แล้วคัดลอก `dist` ไปไว้ในอิมเมจ Python
- รันด้วยผู้ใช้ไม่ใช่ root (`uid 10001`), ฐานข้อมูลอยู่ที่ `/data` (named volume `sentinel-data`)
- `CMD` รัน `alembic upgrade head` แล้วจึงเริ่ม `uvicorn`
- `compose.yaml` ผูกพอร์ตกับ `127.0.0.1:8000` เท่านั้น และตั้งค่าแบบ development (`COOKIE_SECURE=false`)

### ขึ้น production

ตั้ง environment ให้ครบทุกข้อ ไม่เช่นนั้นแอปจะไม่ยอมเริ่ม

```yaml
environment:
  ENVIRONMENT: production
  DATABASE_URL: postgresql+psycopg://USER:PASSWORD@db:5432/sentinel   # หรือ SQLite บน volume
  TRUSTED_ORIGINS: '["https://sentinel.example.com"]'
  ALLOWED_HOSTS: '["sentinel.example.com"]'
  COOKIE_SECURE: "true"
  DEMO_ENABLED: "false"
```

เช็กลิสต์:

1. วาง TLS terminator (nginx, Caddy, load balancer) ไว้หน้าแอป ผู้ใช้ต้องเข้าผ่าน `https://` เพราะ cookie เป็น `__Host-` (ต้อง Secure)
2. ใช้ PostgreSQL ถ้ามีหลาย worker หรือผู้ใช้จำนวนมาก (driver `psycopg` ติดตั้งมากับ `requirements.lock.txt` แล้ว) และอย่าเก็บรหัสผ่านฐานข้อมูลไว้ใน repository ทั้งนี้โค้ดส่วน rate limit รองรับ PostgreSQL แล้ว แต่รายงานทดสอบ v1.0 ระบุว่ายังไม่เคยรันจริงบน PostgreSQL ควรทดสอบเองก่อนใช้งานจริง
3. สำรองฐานข้อมูลเป็นระยะ และลองกู้คืนจริงสักครั้ง (รายงานทดสอบระบุว่ายังไม่เคยทำ)
4. ตั้งงาน `cleanup` เป็นระยะ
5. เปิด MFA ที่ identity provider ที่เกี่ยวข้อง

### อยู่หลัง reverse proxy

แอปรันด้วย `--no-proxy-headers` และไม่อ่าน `X-Forwarded-For` โดยตั้งใจ (กัน IP ปลอม) ผลคือ IP ที่ SENTINEL เห็นจะเป็น IP ของ proxy ซึ่งกระทบ rate limit และ rule ที่แยกตาม IP

ถ้าต้องการ IP จริงของผู้ใช้ ให้ปรับที่ระดับ ASGI server เอง เช่นเพิ่ม `--proxy-headers --forwarded-allow-ips <IP ของ proxy>` ใน `CMD` ของ Dockerfile (หรือ `proxy_headers=True` ใน `scripts/serve.py`) โดยระบุเฉพาะ IP ของ proxy ที่ไว้ใจได้ ห้ามใช้ `*` แล้วควรเขียนเทสต์ยืนยันว่า header ปลอมจากภายนอกไม่ทำงาน

## ปัญหาที่พบบ่อย

| อาการ | สาเหตุ / วิธีแก้ |
| --- | --- |
| `403 Untrusted or missing Origin` ตอน login | เรียกจาก origin ที่ไม่อยู่ใน `TRUSTED_ORIGINS` หรือไม่ส่ง header `Origin` (เช่น curl) |
| `Invalid host header` (400) | hostname ไม่อยู่ใน `ALLOWED_HOSTS` |
| แอปไม่ยอมเริ่ม มี `ValueError` จาก settings | ดูข้อความ: ค่า production ไม่ครบ, `TRUSTED_ORIGINS` มี `/` ท้าย, หรือ JSON list ผิดรูปแบบ (ต้องเป็น `'["..."]'`) |
| Login ได้แต่ทุกอย่างเป็น 401 บน http | ตั้ง `COOKIE_SECURE=true` แต่เข้าผ่าน `http://` (cookie `__Host-` ไม่ถูกส่ง) |
| ไม่เห็น rule ใน Settings / ไม่มี alert | rule ถูกติดตั้งตอนแอปเริ่มทำงาน ให้ตรวจว่า `alembic upgrade head` สำเร็จแล้วรีสตาร์ทแอป (ถ้าใช้โค้ดก่อนการแก้ให้ seed ตอนเริ่มแอป ให้รัน CLI คำสั่งใดก็ได้หนึ่งครั้ง) |
| ปุ่ม demo ไม่ขึ้น | ต้อง `ENVIRONMENT=development` และ `DEMO_ENABLED=true` |
| เปิด `/` แล้วได้ 404 | ยังไม่ได้ `npm run build` (ไม่มี `frontend/dist`) |
