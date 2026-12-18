# สถาปัตยกรรมของ SENTINEL

## ภาพรวม

SENTINEL เป็นแอปเดียว (single origin) ที่ FastAPI เสิร์ฟทั้ง API (`/api/*`) และไฟล์ frontend ที่ build แล้ว (`frontend/dist`) การทำแบบนี้ทำให้ไม่ต้องเปิด CORS กว้าง และใช้ cookie แบบ `SameSite=Strict` ได้

```
Browser (React SPA)
   │  fetch /api/...  (cookie + X-CSRF-Token)
   ▼
FastAPI ── middleware: TrustedHost → CORS → BodyLimit → boundary (Origin check, security headers)
   │
   ├─ routers/   auth · monitor · settings · reports · demo · ingest
   ├─ dependencies.py   session → rate limit → CSRF → role
   └─ services/
        events.py     record_event()  ──►  detection.evaluate()  ──►  Alert
        ingest.py     สร้าง/เพิกถอน log source, ตรวจ API key (hash)
        queries.py    summary_data() / filters()
        demo.py       สร้างข้อมูลจำลอง

ระบบภายนอก (sshd, IdP, proxy ...)
   │  POST /api/ingest/events  (Authorization: Bearer <API key>, ไม่ใช้ cookie)
   └─► routers/ingest.py ── ตรวจ key ── ตรวจทีละ event ── record_event()
   ▼
SQLAlchemy ── SQLite (WAL, foreign_keys=ON) หรือ PostgreSQL
```

ถ้าไม่มีโฟลเดอร์ `frontend/dist` FastAPI จะรันเฉพาะ API (ใช้ตอนพัฒนาคู่กับ Vite dev server)

## Data flow ตั้งแต่รับ event จนถึงหน้า Dashboard

แผนภาพนี้สรุปเส้นทางหลักของ event ทั้งจาก SENTINEL เองและจากระบบภายนอก โดย event ที่ผ่านการบันทึกจะเข้าสู่ detection engine เดียวกัน (ยกเว้นชนิด event ที่ rule ไม่ได้ใช้ตรวจจับ)

```mermaid
flowchart TD
    A[ผู้ใช้ Login / ใช้งาน SENTINEL] --> B[FastAPI routers]
    C[ระบบภายนอก เช่น SSH / Proxy] --> D[Log Ingestion API]
    D --> E[ตรวจ API Key และ Validate Event]
    E --> F[ตรวจ Event ซ้ำ]
    B --> G[record_event()]
    F --> G
    G --> I[detection.evaluate()]
    I --> J{เข้าเงื่อนไข Rule หรือไม่?}
    J -->|ใช่| K[เตรียม Alert + Evidence + History]
    J -->|ไม่ใช่| L[ไม่มี Alert เพิ่ม]
    K --> M[Commit transaction]
    L --> M
    M --> N[(SQLite / PostgreSQL)]
    N --> O[Dashboard / Investigation / Reports]
```


## Data flow หลัก: จาก event ไปเป็น alert

1. มีเหตุการณ์เกิดขึ้น เช่น `POST /api/auth/login` ล้มเหลว
2. Router เรียก `record_event(db, type, ip, user_id, metadata)` ใน `services/events.py`
   - metadata ผ่าน allowlist (เก็บเฉพาะ key ที่กำหนด, ค่าต้องเป็น str/int/bool/None, ตัดสตริงที่ 200 ตัวอักษร) จึงไม่มีทางเผลอเก็บรหัสผ่านหรือ token
   - กำหนด severity เริ่มต้นตามชนิด event
3. `flush()` แล้วเรียก `detection.evaluate(db, event)` ทันที (ใน transaction เดียวกัน)
4. `evaluate` วนทุก rule ที่ `enabled` ถ้าเข้าเงื่อนไข เรียก `make_alert()` ซึ่งจะ dedup แล้วสร้าง `Alert` + `AlertEvidence` + `AlertHistory` แถวแรก
5. Router `commit()`

ชนิด event ที่ถูกส่งเข้า `evaluate` มีแค่ `login_failed`, `login_success`, `unauthorized_access` ชนิดอื่นถูกบันทึกเป็น audit trail เฉย ๆ

### เส้นทางที่สอง: event จากระบบภายนอก

`POST /api/ingest/events` ใช้ `record_event()` และ `evaluate()` ตัวเดียวกับเส้นทางข้างบน ต่างกันที่ต้นทาง:

1. ตรวจ API key จาก header `Authorization: Bearer` โดย hash แล้วหาในตาราง `ingest_sources` (key ที่ผิด/ถูก revoke ได้ `401` เหมือนกัน และถูกจำกัดอัตรา)
2. ตรวจแต่ละ event แยกกัน (schema, ช่วงเวลา ±ที่อนุญาต) event ที่ไม่ผ่านถูกปฏิเสธเดี่ยว ๆ
3. กัน event ซ้ำด้วย unique `(source_id, external_id)` ส่งซ้ำได้ผล `duplicate` แทน error
4. เรียง event ตามเวลาที่เกิด แล้วบันทึกทีละตัวใน savepoint (`begin_nested`) พร้อม `source`/`source_id`/`external_id` และ `is_demo=false` จากนั้นรัน `evaluate()` เหมือนเดิม
5. `commit()` ทีเดียวทั้ง batch

เวลาที่ใช้ตรวจ rule คือ `occurred_at` ที่ผู้ส่งบอก ไม่ใช่เวลาที่รับ จึงเทียบ window ตามเวลาจริงของเหตุการณ์ได้ แต่ event ที่มาช้าข้าม request จะไม่ทำให้ rule ย้อนไปตรวจ event ก่อนหน้าซ้ำ รายละเอียดใน [API.md](API.md#log-ingestion)

### Event ที่ระบบบันทึกเอง

| event_type | เกิดเมื่อ | severity เริ่มต้น |
| --- | --- | --- |
| `login_success` | login สำเร็จ | low |
| `login_failed` | รหัสผิด / ไม่มี user / user ถูกปิด | medium |
| `logout` | logout | low |
| `unauthorized_access` | เรียก API โดยไม่มี session หรือใช้ API key ingestion ที่ผิด (ไม่เกิน 5 ครั้ง/นาที/IP) หรือ analyst เรียก endpoint ของ admin | high |
| `suspicious_activity` | โดน rate limit ตอน login | high |
| `privilege_changed` | สร้าง user, เปลี่ยน role/สถานะ, CLI สร้าง/reset, สร้าง/เพิกถอน log source | medium |
| `rule_changed` | เปิด/ปิด rule | low |
| `alert_updated` | เปลี่ยนสถานะ alert | low |
| `report_exported` | export รายงาน | low |
| `demo_seeded` | seed ข้อมูลจำลอง | low |

## โมเดลข้อมูล

ดู DDL เต็มที่ [schema.sql](schema.sql) (migration 0004) ส่วน migration เป็นต้นฉบับจริง

| ตาราง | หน้าที่ | จุดสำคัญ |
| --- | --- | --- |
| `users` | บัญชีผู้ใช้ | `role` ∈ {admin, analyst}, `username` unique (เก็บเป็นตัวพิมพ์เล็ก) |
| `sessions` | session ที่ login อยู่ | เก็บ **SHA-256 ของ token** ไม่เก็บ token จริง, มี `csrf_token`, `last_seen_at`, `expires_at` |
| `security_events` | event ทั้งหมด | `metadata_json`, `is_demo`, index ตาม (is_demo, event_type, occurred_at) และ (source_ip, occurred_at); event ที่รับจากระบบภายนอกมี `source` (ชื่อ log source), `source_id` (FK) และ `external_id` โดย `(source_id, external_id)` เป็น unique ส่วน event ที่ระบบสร้างเองเป็น NULL ทั้งสามคอลัมน์ |
| `ingest_sources` | log source และ API key | เก็บ `key_hash` (SHA-256, unique) กับ `key_prefix` ไม่เก็บ key จริง, `name` unique, `revoked_at` ไม่เป็น NULL = ใช้ไม่ได้แล้ว, `last_used_at` อัปเดตอย่างมากทุก 60 วินาที |
| `detection_rules` | rule และพารามิเตอร์ | CHECK constraint บังคับให้ AUTH-002/003 มีพารามิเตอร์ครบ |
| `alerts` | alert | `status` ∈ {open, investigating, resolved}, `dedup_key` unique |
| `alert_evidence` | event ที่เป็นหลักฐานของ alert | PK คู่ (alert_id, event_id), สูงสุด 200 แถวต่อ alert |
| `alert_history` | ประวัติเปลี่ยนสถานะ + โน้ต | บันทึกผู้ทำ (`actor_id`) และสถานะเก่า/ใหม่ |
| `rate_buckets` | ตัวนับ rate limit | key เป็น hash, ใช้ร่วมกันได้หลาย worker |

เวลาทุกอย่างใน DB เป็น **UTC แบบ naive** เพื่อให้พฤติกรรม SQLite กับ PostgreSQL ตรงกัน API ส่งออกเป็น ISO 8601 ลงท้าย `Z`

## Live vs Demo

ทุก event และ alert มีคอลัมน์ `is_demo` event ที่รับผ่าน ingestion เป็น live เสมอ (`is_demo=false`) ทุก query กรองด้วย `scope` (`live` หรือ `demo`) และ detection ก็เทียบเฉพาะ event ที่ `is_demo` เท่ากัน ข้อมูลจำลองจึงไม่ปนกับข้อมูลจริง และ endpoint demo รับเฉพาะ IP ในช่วง documentation (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`)

## Frontend

SPA แบบ React Router ใน `frontend/src`

| ไฟล์ | หน้าที่ |
| --- | --- |
| `main.tsx` | เรียก `/auth/me` ตอนเปิดแอปเพื่อดูว่ามี session ไหม, ให้ context `Auth` |
| `Layout.tsx` | Sidebar, ตัวเลือก scope/ช่วงวัน, ปุ่ม refresh, routing ของหน้าหลัก |
| `api.ts` | `fetch` wrapper: ใส่ `X-CSRF-Token` ให้ทุก request ที่ไม่ใช่ GET, ยิง event `session-expired` เมื่อได้ 401 |
| `shared.tsx` | hook `useData`, component กราฟ/การ์ด/ตาราง ที่ใช้ร่วมกัน |
| `pages/*` | Overview, Events, Alerts, AlertDetail, Analytics, Reports, SettingsPage (admin เห็นแผง Log sources: สร้าง/เพิกถอน source และเห็น key ครั้งเดียว), Login |

CSRF token อยู่ในหน่วยความจำของหน้าเว็บเท่านั้น (ไม่เขียนลง localStorage) หลังรีเฟรชหน้า แอปจะขอ token ใหม่จาก `/auth/me`

## Migration

| Revision | เนื้อหา |
| --- | --- |
| `0001` | schema เดิมของ starter (v0.1) |
| `0002` | schema มาตรฐาน: sessions, alerts, evidence, history, rules, rate buckets ฯลฯ |
| `0003` | พารามิเตอร์ของ rule (`max_attempts_per_account`, `min_accounts`, `min_source_ips`) |
| `0004` | log ingestion: ตาราง `ingest_sources` และคอลัมน์ `source`, `source_id`, `external_id` ใน `security_events` (migration ไปข้างหน้าอย่างเดียว downgrade ถูกปฏิเสธ) |

Docker image จะรัน `alembic upgrade head` ให้อัตโนมัติทุกครั้งที่ container เริ่ม
