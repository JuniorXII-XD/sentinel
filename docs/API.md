# API reference

Base path: `/api` · รูปแบบข้อมูล: JSON · เวลา: ISO 8601 UTC (ลงท้าย `Z`)

ในโหมดที่ไม่ใช่ production จะดู OpenAPI schema ได้ที่ `/api/openapi.json` (ปิด Swagger UI/ReDoc ไว้เพราะ CSP เป็น self-only)

## การยืนยันตัวตนและข้อกำหนดของ request

| เรื่อง | รายละเอียด |
| --- | --- |
| Session | Cookie `sentinel_session` (หรือ `__Host-sentinel` เมื่อ `COOKIE_SECURE=true`) แบบ `HttpOnly; SameSite=Strict` |
| Origin | request แบบ `POST/PUT/PATCH/DELETE` **ทุกตัว (รวม login)** ต้องมี header `Origin` ที่อยู่ใน `TRUSTED_ORIGINS` ไม่งั้นได้ `403` ข้อยกเว้นเดียวคือ `POST /api/ingest/events` **ที่มี `Authorization: Bearer` มาด้วย** (ดู [Log ingestion](#log-ingestion)) |
| CSRF | request ที่ไม่ใช่ GET/HEAD/OPTIONS หลัง login ต้องส่ง `X-CSRF-Token` ที่ได้จาก `/auth/login` หรือ `/auth/me` ไม่งั้นได้ `403` |
| ขนาด body | สูงสุด 16,384 ไบต์ เกินได้ `413` (ยกเว้น `/api/ingest/events` ที่ขยายเป็น `INGEST_MAX_BATCH × 1 KiB + 4 KiB` ซึ่งเป็น 106,496 ไบต์ตามค่าเริ่มต้น) |
| Rate limit | ผู้ใช้ที่ login แล้ว 240 request/นาที, เกินได้ `429` พร้อม `Retry-After` |
| Validation | ทุก body ใช้ `extra="forbid"` field แปลกปลอมจะถูกปฏิเสธ; error เป็น `422` `{"detail":"Invalid request","fields":[...]}` |

### Role

| Role | สิทธิ์ |
| --- | --- |
| `analyst` | อ่านทุกอย่าง + export รายงาน |
| `admin` | ทำได้ทุกอย่างของ analyst + เปลี่ยนสถานะ alert, จัดการ user, เปิด/ปิด rule, ใช้ endpoint demo |

`POST /api/ingest/events` ไม่ใช้ session และไม่ใช้ role แต่ใช้ API key ของ log source (ดูหัวข้อ Log ingestion)

analyst ที่เรียก endpoint ของ admin จะได้ `403` และเกิด event `unauthorized_access` (ซึ่งอาจเข้า rule ACCESS-001)

## Endpoint ทั้งหมด

| Method | Path | สิทธิ์ | หน้าที่ |
| --- | --- | --- | --- |
| GET | `/api/health` | public | ตรวจสุขภาพ `{"status":"ok","project":"SENTINEL","version":"1.1.0"}` |
| POST | `/api/auth/login` | public | login |
| GET | `/api/auth/me` | login | ข้อมูล user + CSRF token ปัจจุบัน |
| POST | `/api/auth/logout` | login | logout (204) |
| GET | `/api/overview` | login | สรุปตัวเลข/กราฟของหน้า Overview และ Analytics |
| GET | `/api/events` | login | รายการ event (แบ่งหน้า, ค้นหา, กรอง) |
| GET | `/api/alerts` | login | รายการ alert (แบ่งหน้า, กรอง) |
| GET | `/api/alerts/{id}` | login | รายละเอียด alert + events (หลักฐาน) + history |
| PATCH | `/api/alerts/{id}` | admin | เปลี่ยนสถานะ alert |
| GET | `/api/settings` | login | ค่าตั้งระบบ + รายการ rule |
| GET | `/api/settings/users` | admin | รายชื่อผู้ใช้ (สูงสุด 500) |
| POST | `/api/settings/users` | admin | สร้างผู้ใช้ (201) |
| PATCH | `/api/settings/users/{id}` | admin | เปลี่ยน role / เปิด-ปิดบัญชี |
| PATCH | `/api/settings/rules/{id}` | admin | เปิด/ปิด rule |
| GET | `/api/settings/ingest-sources` | admin | รายการ log source (ไม่มี key เต็ม) |
| POST | `/api/settings/ingest-sources` | admin | สร้าง log source และได้ API key ครั้งเดียว (201) |
| POST | `/api/settings/ingest-sources/{id}/revoke` | admin | เพิกถอน log source (ถาวร) |
| POST | `/api/ingest/events` | API key | รับ security events จากระบบอื่นเป็น batch |
| GET | `/api/reports/summary` | login | ข้อมูลสรุปชุดเดียวกับ `/overview` |
| POST | `/api/reports/export` | login | ดาวน์โหลด CSV หรือ PDF |
| POST | `/api/demo/events` | admin (dev) | ยิง event จำลองเดี่ยว (201) |
| POST | `/api/demo/seed` | admin (dev) | สร้างชุดข้อมูลจำลอง |

Endpoint `/api/demo/*` ตอบ `404` เสมอ ถ้าไม่ใช่ `ENVIRONMENT=development` + `DEMO_ENABLED=true`

## Query parameter ที่ใช้ร่วมกัน

| พารามิเตอร์ | ค่า | ค่าเริ่มต้น |
| --- | --- | --- |
| `scope` | `live` \| `demo` | `live` |
| `days` | 1–90 | `7` |
| `page` | 1–100000 | `1` |
| `page_size` | 1–100 | `20` |

`/events` เพิ่ม: `q` (ค้น IP / ชนิด event / account / ชื่อ log source, ≤100 ตัวอักษร, wildcard ถูกมองเป็นตัวอักษรธรรมดา), `event_type`, `severity`, `source` (ชื่อ log source ตรงตัว ≤40 ตัวอักษร)
`/alerts` เพิ่ม: `status` (`open|investigating|resolved`), `severity` (`low|medium|high|critical`)

Response แบบแบ่งหน้า: `{"items":[...],"total":N,"page":1,"page_size":20}`

## ตัวอย่าง

ตัวอย่างด้านล่างใช้ `curl` กับเซิร์ฟเวอร์ที่ `127.0.0.1:8000`

```bash
BASE=http://127.0.0.1:8000
H_ORIGIN="Origin: $BASE"

# 1) login (เก็บ cookie ไว้ใน jar) แล้วดึง csrf_token ออกมา
CSRF=$(curl -s -c jar -H "$H_ORIGIN" -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"รหัสผ่านของคุณ"}' \
  $BASE/api/auth/login | python3 -c 'import sys,json;print(json.load(sys.stdin)["csrf_token"])')

# 2) อ่านข้อมูล (GET ไม่ต้องใช้ CSRF)
curl -s -b jar "$BASE/api/overview?scope=live&days=7"
curl -s -b jar "$BASE/api/alerts?status=open&severity=high"

# 3) เปลี่ยนสถานะ alert — ต้องส่ง updated_at ล่าสุดของ alert มาด้วย
curl -s -b jar -X PATCH -H "$H_ORIGIN" -H "X-CSRF-Token: $CSRF" \
  -H 'Content-Type: application/json' \
  -d '{"status":"investigating","note":"กำลังตรวจสอบ log ฝั่ง IdP","expected_updated_at":"2026-11-17T06:18:12.053057Z"}' \
  $BASE/api/alerts/1

# 4) export รายงาน
curl -s -b jar -X POST -H "$H_ORIGIN" -H "X-CSRF-Token: $CSRF" \
  "$BASE/api/reports/export?format=pdf&scope=live&days=7" -o report.pdf
```

## Log ingestion

ให้ระบบภายนอก (เช่น SSH server, identity provider, reverse proxy) ส่ง event เข้ามาให้ SENTINEL ตรวจด้วย rule เดียวกับ event ที่ระบบบันทึกเอง event ที่รับเข้ามาเป็นข้อมูล **live** เสมอ (`is_demo=false`) และมีชื่อ log source ติดไปด้วย (แสดงเป็น `via <ชื่อ>` ในหน้า Events)

### 1) สร้าง log source และรับ API key

ทำได้สองทาง: หน้า Settings → Log sources (admin) หรือ CLI `python -m app.cli create-ingest-source --name ssh-prod` key หน้าตาเป็น `snt_...` **แสดงครั้งเดียวเท่านั้น** ฐานข้อมูลเก็บเฉพาะ SHA-256 hash กับ prefix 12 ตัวแรกไว้ให้ดูว่าเป็น key ไหน ทำหายต้องสร้าง source ใหม่ (ยังไม่มี key rotation)

`POST /api/settings/ingest-sources` body `{"name": "ssh-prod"}` (ขึ้นต้นด้วยตัวอักษร/ตัวเลข ใช้ได้ `A-Z a-z 0-9 ช่องว่าง _ . -` ยาวไม่เกิน 40) ได้ `201` พร้อม `api_key` | ถ้าชื่อซ้ำ หรือมี source ที่ใช้งานอยู่ครบ 50 แล้วได้ `409`

`POST /api/settings/ingest-sources/{id}/revoke` ทำให้ key ใช้ไม่ได้ทันทีและถาวร เรียกซ้ำได้ผลเหมือนเดิม event ที่เคยรับไว้ยังอยู่

### 2) ส่ง event

```bash
curl -s -X POST http://127.0.0.1:8000/api/ingest/events \
  -H "Authorization: Bearer $SENTINEL_INGEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"events":[{
        "external_id": "sshd-web01-2026-12-17T09:51:09.066Z-1",
        "event_type": "login_failed",
        "source_ip": "203.0.113.50",
        "occurred_at": "2026-12-17T09:51:09Z",
        "account": "root",
        "reason": "ssh_auth_failed"
      }]}'
```

ไม่ต้องส่ง `Origin` หรือ `X-CSRF-Token` เพราะ endpoint นี้ไม่อ่าน cookie เลย

| ฟิลด์ | จำเป็น | กฎ |
| --- | --- | --- |
| `external_id` | ใช่ | id ของ event ในระบบต้นทาง ตัวอักษร ASCII ที่พิมพ์ได้ ไม่มีช่องว่าง ยาว 1–100 ใช้กันส่งซ้ำ: คู่ (source, `external_id`) ต้องไม่ซ้ำ |
| `event_type` | ใช่ | `login_failed`, `login_success`, `logout`, `unauthorized_access`, `privilege_changed`, `suspicious_activity` (ชนิดที่ระบบใช้บันทึก audit ของตัวเอง เช่น `report_exported` ส่งเข้ามาไม่ได้) |
| `source_ip` | ใช่ | IPv4 หรือ IPv6 ที่ถูกต้อง |
| `occurred_at` | ใช่ | ข้อความ ISO 8601 **ที่มี time zone** (เช่น `Z` หรือ `+07:00`) ระบบแปลงเป็น UTC ให้ ตัวเลข timestamp หรือเวลาที่ไม่มี time zone ถูกปฏิเสธ |
| `account` | ไม่ | `a-z A-Z 0-9 _ . @ + -` ยาว 1–80 แปลงเป็นตัวพิมพ์เล็ก |
| `reason` | ไม่ | ข้อความ ≤200 ตัวอักษร ห้ามมี control character |
| `path` | ไม่ | ข้อความ ≤200 ตัวอักษร ห้ามมี control character |

ฟิลด์อื่นที่ไม่อยู่ในตารางถูกปฏิเสธ (`extra="forbid"`) ระดับความรุนแรง (severity) ระบบกำหนดเอง ผู้ส่งกำหนดไม่ได้

### 3) ผลลัพธ์

ได้ `200` เมื่อ request ถูกต้องตามรูปแบบ แม้บาง event จะถูกปฏิเสธ ให้ดู `results` รายตัว:

```json
{
  "accepted": 1, "duplicates": 0, "rejected": 1,
  "results": [
    {"index": 0, "status": "accepted",  "external_id": "a1", "event_id": 42},
    {"index": 1, "status": "rejected",  "reason": "invalid_fields: source_ip"}
  ]
}
```

- `status` เป็น `accepted` | `duplicate` | `rejected`
- `reason` ของ `rejected` บอกเฉพาะ **ชื่อฟิลด์** ที่ผิด (`invalid_fields: ...`) หรือ `occurred_at_out_of_range` และจะไม่สะท้อนค่าที่ส่งมา
- ส่ง event เดิมซ้ำ (ใน batch เดียวกันหรือข้าม request) ได้ `duplicate` ไม่เกิด event ซ้ำ จึงลอง retry ได้อย่างปลอดภัย
- event ใน batch ถูกประมวลผลตามเวลาที่เกิดจากเก่าไปใหม่ เพื่อให้ rule แบบ time-window เห็นลำดับที่ถูกต้อง

| Status | ความหมาย |
| --- | --- |
| 200 | ประมวลผลแล้ว ดู `results` |
| 401 | key ไม่มี/ผิดรูป/ไม่รู้จัก/ถูก revoke (ข้อความเดียวกันทุกกรณี) พร้อม `WWW-Authenticate: Bearer` |
| 413 | body ใหญ่กว่าเพดานของ endpoint นี้ |
| 422 | รูปทรง request ผิด: ไม่มี `events`, ว่าง, หรือเกิน `INGEST_MAX_BATCH` |
| 429 | เกิน rate limit มี `Retry-After` |

### ขีดจำกัด (ตั้งผ่าน environment ดู [DEVELOPMENT.md](DEVELOPMENT.md))

| ค่า | ค่าเริ่มต้น | ความหมาย |
| --- | --- | --- |
| `INGEST_MAX_BATCH` | 100 | จำนวน event ต่อ request (1–500) |
| `INGEST_MAX_AGE_DAYS` | 7 | ไม่รับ event ที่เก่ากว่านี้ (1–90) และไม่รับ event ที่อยู่ในอนาคตเกิน 5 นาที |
| `INGEST_REQUESTS_PER_MINUTE` | 60 | ต่อ key (1–6000) |

key ที่ผิดนับแยกต่างหาก: เกิน 30 ครั้ง/นาที/IP ได้ `429` และบันทึกเป็น `unauthorized_access` (reason `invalid_ingest_key`) ไม่เกิน 5 ครั้ง/นาที/IP

### สิ่งที่ต้องรู้ก่อนใช้งานจริง

- **SENTINEL เชื่อ `source_ip` และเวลาที่ผู้ส่งบอกมา** ผู้ที่ถือ key จึงทำให้เกิด/ไม่เกิด alert ได้ ควรเก็บ key เหมือนรหัสผ่านและใช้ key แยกต่อระบบต้นทาง
- rule นับ event จากทุก source รวมกันใน scope live ถ้าสอง source เห็น IP เดียวกัน การนับจะรวมกัน
- event ที่มาช้าและเก่ากว่า event ที่ประมวลผลไปแล้วใน **request ก่อนหน้า** จะถูกเก็บ แต่ rule ไม่ย้อนไปตรวจซ้ำ (ภายใน batch เดียวกันเรียงให้แล้ว) ถ้าระบบต้นทางส่งช้า ให้ส่งตามลำดับเวลา
- rule ACCESS-001 ไม่เกิดจาก event ที่ส่งเข้ามา เพราะต้องรู้ว่าเป็นผู้ใช้ของ SENTINEL คนไหน
- ยังไม่มีนโยบายลบ event เก่า (retention)

### สคริปต์ตัวอย่าง

`scripts/forward_logs.py` (Python stdlib อย่างเดียว) อ่านไฟล์หรือ stdin แล้วส่งเป็น batch รองรับ `--format jsonl` (หนึ่ง event ต่อบรรทัดตามตารางด้านบน) และ `--format sshd` (ผลของ `journalctl -u ssh -o short-iso-precise` ต้องมี time zone) อ่าน key จาก environment `SENTINEL_INGEST_KEY` เท่านั้น ไม่รับทาง argument เพื่อไม่ให้ไปโผล่ในรายการ process

```bash
export SENTINEL_INGEST_KEY=snt_...
journalctl -u ssh -o short-iso-precise --since "-1h" \
  | python scripts/forward_logs.py --url https://sentinel.example.com --format sshd
python scripts/forward_logs.py --url http://127.0.0.1:8000 --format sshd --dry-run auth.log   # ดูก่อนส่งจริง
```

Exit code: `0` สำเร็จ, `1` มี event ถูกปฏิเสธ, `2` ส่งไม่สำเร็จหรือไม่มี key `external_id` ของ sshd คำนวณจาก hash ของบรรทัด จึงรันซ้ำกับไฟล์เดิมได้โดยไม่เกิดซ้ำ (บรรทัดที่เหมือนกันทุกตัวอักษรในไฟล์เดียวกันจะได้เลขลำดับต่อท้ายต่างกัน)

## รายละเอียดบาง endpoint

### `POST /api/auth/login`

Body: `{"username": "...", "password": "..."}` (username ใช้ได้เฉพาะ `a-z A-Z 0-9 _ . -` และจะถูกแปลงเป็นตัวพิมพ์เล็ก)

| Status | ความหมาย |
| --- | --- |
| 200 | `{"user": {id, username, role, is_active}, "csrf_token": "..."}` + ตั้ง cookie |
| 401 | `Invalid username or password` (ข้อความเดียวกันทุกกรณี และใช้เวลา hash ใกล้เคียงกัน) |
| 429 | พลาดเกิน 8 ครั้ง/5 นาที ต่อคู่ (username, IP) หรือ 20 ครั้ง/5 นาที ต่อ IP, มี `Retry-After: 300` |

### `PATCH /api/alerts/{id}`

Body: `{"status": "open|investigating|resolved", "note": "...", "expected_updated_at": "<updated_at ที่เห็นล่าสุด>"}`

- `note` จำเป็น (1–2000 ตัวอักษร, ห้ามว่าง)
- ถ้ามีคนแก้ไปก่อน (ค่า `updated_at` ไม่ตรง) ได้ `409 Alert changed. Refresh before saving.`
- เมื่อเป็น `resolved` ระบบตั้ง `resolved_at` ให้ เมื่อกลับไปสถานะอื่นจะล้างค่า

### `POST /api/settings/users`

Body: `{"username": "...", "password": "<อย่างน้อย 12 ตัว>", "role": "analyst|admin"}` ได้ `201` หรือ `409` ถ้าชื่อซ้ำ

### `PATCH /api/settings/users/{id}`

Body: `{"role": "...", "is_active": true|false}` — แก้ตัวเองไม่ได้ (`400`) เพื่อให้เหลือ admin อย่างน้อยหนึ่งคนเสมอ และ session ทั้งหมดของผู้ถูกแก้จะถูกเพิกถอน

### `POST /api/reports/export`

| `format` | ผลลัพธ์ |
| --- | --- |
| `csv` (ค่าเริ่มต้น) | UTF-8 พร้อม BOM, สรุปตัวเลข + แนวโน้มรายวัน + คำแนะนำ + event ล่าสุดสูงสุด 10,000 แถว, เซลล์ที่ขึ้นต้นด้วย `= + - @` ถูกใส่ `'` นำหน้ากัน formula injection |
| `pdf` | A4, ตัวเลขสรุป, severity/สถานะ, แนวโน้มรายวัน, คำแนะนำ |

ชื่อไฟล์: `sentinel-<scope>-<days>d.<format>` ทุกครั้งที่ export จะมี event `report_exported`

ตัวอย่างไฟล์จริงอยู่ที่ [sample-reports/](sample-reports)

## รหัสข้อผิดพลาดทั่วไป

| Status | ความหมาย |
| --- | --- |
| 400 | ทำสิ่งที่ไม่อนุญาต เช่น แก้ role ของตัวเอง |
| 401 | ไม่มี/หมดอายุ session (absolute `SESSION_HOURS` หรือ idle `IDLE_MINUTES`) หรือบัญชีถูกปิด |
| 403 | Origin ไม่น่าเชื่อถือ, CSRF ไม่ผ่าน, หรือสิทธิ์ไม่พอ |
| 404 | ไม่พบ resource (หรือ endpoint demo ที่ปิดอยู่) |
| 409 | ข้อมูลชนกัน (ชื่อซ้ำ, alert ถูกแก้ไปก่อน) |
| 413 | body ใหญ่เกินไป |
| 422 | ข้อมูลที่ส่งมาไม่ถูกต้อง |
| 429 | เกิน rate limit |
| 500 | `Internal server error` (ไม่เปิดเผยรายละเอียดภายใน) |
