# Security

เอกสารนี้สรุปมาตรการที่โค้ดทำจริง และสิ่งที่ระบบ **ไม่** ครอบคลุม เพื่อไม่ให้เข้าใจผิดว่าได้รับการรับรองด้านความปลอดภัย

## มาตรการที่มี

### รหัสผ่านและ session

- เก็บรหัสผ่านด้วย **Argon2id** (time 3, memory 64 MiB, parallelism 2) และ rehash อัตโนมัติถ้าพารามิเตอร์เปลี่ยน
- login กับ user ที่ไม่มีอยู่ยังคำนวณ hash กับ dummy hash เพื่อลดช่องโหว่แบบ timing และข้อความ error เหมือนกันทุกกรณี
- Session token สุ่ม 32 ไบต์ เก็บในฐานข้อมูลเป็น **SHA-256** เท่านั้น
- Cookie: `HttpOnly`, `SameSite=Strict`, ถ้า `COOKIE_SECURE=true` จะใช้ชื่อ `__Host-sentinel` (ผูกกับ host, บังคับ `Secure` และ `path=/`)
- login ใหม่จะหมุน session (ลบ session เดิมของ cookie ที่ส่งมา) และเก็บกวาด session ที่หมดอายุ
- Session หมดอายุทั้งแบบสัมบูรณ์ (`SESSION_HOURS`, ค่าเริ่มต้น 8 ชม.) และแบบไม่ใช้งาน (`IDLE_MINUTES`, 30 นาที)
- เปลี่ยน role / ปิดบัญชี / reset password ผ่าน CLI จะเพิกถอน session ทั้งหมดของผู้ถูกแก้

### การป้องกัน request

- **CSRF**: token ต่อ session เทียบด้วย `secrets.compare_digest` สำหรับทุก method ที่ไม่ใช่ GET
- **Origin check**: mutating request ต้องมี `Origin` ตรงกับ `TRUSTED_ORIGINS` ข้อยกเว้นเดียวคือ path `/api/ingest/events` ตรงตัว **และ** มี header `Authorization: Bearer` เท่านั้น (path อื่น หรือไม่มี Bearer ยังโดนตรวจเหมือนเดิม) เหตุผลคือ request แบบนี้มาจากโปรแกรม ไม่ใช่ browser และไม่อ่าน cookie จึงไม่มีความเสี่ยง CSRF
- **TrustedHost**: รับเฉพาะ `ALLOWED_HOSTS` (ห้ามใช้ wildcard)
- **CORS**: เฉพาะ origin ที่ไว้ใจ, method `GET/POST/PATCH/OPTIONS`, header `Content-Type` และ `X-CSRF-Token`
- จำกัด body ที่ 16 KiB (เฉพาะ `/api/ingest/events` ขยายเป็น `INGEST_MAX_BATCH × 1 KiB + 4 KiB`)
- ไม่เชื่อ `X-Forwarded-For` — IP ที่ใช้คือ `request.client.host` เท่านั้น
- Security headers ทุก response: `Content-Security-Policy` (self-only), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, และ `Strict-Transport-Security` เมื่อ `COOKIE_SECURE=true`; `/api/*` มี `Cache-Control: no-store`
- error ภายในตอบเป็น `Internal server error` และ log เฉพาะชื่อชนิดของ exception

### Rate limiting

ตัวนับเก็บในฐานข้อมูลด้วยการ upsert แบบ atomic จึงใช้ร่วมกันได้หลาย worker และ key ถูก hash ก่อนเก็บ

| ขอบเขต | ขีดจำกัด |
| --- | --- |
| login ต่อ IP | 20 ครั้ง / 5 นาที |
| login ต่อคู่ (username, IP) | 8 ครั้ง / 5 นาที |
| API ต่อผู้ใช้ที่ login แล้ว | 240 ครั้ง / นาที |
| บันทึก `unauthorized_access` ต่อ IP | 5 ครั้ง / นาที |
| endpoint demo ต่อ admin | 60 ครั้ง / นาที |
| ingestion ต่อ API key | 60 ครั้ง / นาที (`INGEST_REQUESTS_PER_MINUTE`) |
| API key ผิดต่อ IP | 30 ครั้ง / นาที แล้วได้ `429` (บันทึกเป็น `unauthorized_access` ไม่เกิน 5 ครั้ง / นาที) |

### API key ของ log source (ingestion)

- key รูป `snt_` + สุ่ม 32 ไบต์ (`secrets.token_urlsafe`) **เก็บเฉพาะ SHA-256 hash** แสดงเต็มครั้งเดียวตอนสร้าง หลังจากนั้นเห็นได้แค่ prefix 12 ตัวแรก
- key ไม่ถูกเขียนลง log, event, metadata หรือไฟล์ export (มีเทสต์ตรวจ)
- key ที่ไม่รู้จัก ผิดรูป หรือถูก revoke ได้คำตอบ `401` ข้อความเดียวกันหมด ผู้โจมตีแยกไม่ได้ว่า key เคยมีอยู่หรือไม่
- key ทำได้อย่างเดียวคือ **เขียน** event ชนิดที่อนุญาตเข้า scope live อ่านข้อมูลใด ๆ ไม่ได้ และส่งชนิด event ที่เป็น audit ภายในของระบบ (เช่น `report_exported`, `alert_updated`) ไม่ได้
- ชื่อ source ที่ติดกับ event มาจากฝั่งเซิร์ฟเวอร์ (ชื่อที่ admin ตั้ง) ผู้ส่งอ้างเป็น source อื่นไม่ได้ ระดับ severity ก็กำหนดฝั่งเซิร์ฟเวอร์
- การตรวจ input ทำรายตัว: event ที่ไม่ผ่านถูกปฏิเสธเดี่ยว ๆ และข้อความ error บอกแค่ชื่อฟิลด์ ไม่สะท้อนค่าที่ส่งมา
- สร้างและ revoke source มี audit event (`privilege_changed` พร้อม reason `ingest_source_created` / `ingest_source_revoked`) revoke ถาวรและมีผลทันที

### ข้อมูลและ audit

- Metadata ของ event ผ่าน allowlist ป้องกันการเก็บข้อมูลลับโดยไม่ตั้งใจ
- ทุกการกระทำสำคัญมี event: login/logout, เปลี่ยนสิทธิ์, เปิด/ปิด rule, เปลี่ยนสถานะ alert, export รายงาน
- การเปลี่ยนสถานะ alert บันทึกผู้ทำ, สถานะเก่า/ใหม่ และโน้ต
- CSV export กัน formula injection; ฟิลเตอร์ค้นหาใช้ ORM แบบ parameterized และ escape wildcard
- Constraint ในฐานข้อมูล (CHECK, FK, unique) ซ้ำกับ validation ในแอป

### กฎของโหมด production

`Settings` จะปฏิเสธการเริ่มระบบเมื่อ `ENVIRONMENT=production` และ: `COOKIE_SECURE` ไม่ใช่ `true`, มี origin ที่ไม่ใช่ `https://`, `DEMO_ENABLED=true`, ไม่ได้ตั้ง `ALLOWED_HOSTS` เอง หรือมี `testserver` ใน hosts นอกจากนี้ OpenAPI JSON จะถูกปิด

## สิ่งที่ระบบไม่ทำ / ข้อควรระวัง

- **ไม่มี MFA** ควรเปิดที่ identity provider ของคุณ (รายงานก็แนะนำข้อนี้)
- Alert เป็นเพียงสัญญาณ ไม่ใช่หลักฐานยืนยันการโจมตี
- ตามรายงานทดสอบ v1.0 **ยังไม่ได้ทำ** penetration test อิสระ, load test, ทดสอบ PostgreSQL, ทดสอบ Docker build และ backup/restore drill
- ผล `npm audit` / `pip-audit` เป็น 0 ช่องโหว่ที่ทราบ ณ ตอน release ซึ่งไม่ใช่ใบรับรองความปลอดภัย และ lockfile ของ Python ไม่ได้ pin hash ของแพ็กเกจ
- Rate limit แบบ fixed window ที่เก็บในฐานข้อมูล ทุก request ที่ login แล้วจึงมีการเขียนฐานข้อมูลหนึ่งครั้ง ถ้ามีผู้ใช้จำนวนมากควรประเมินภาระ
- `source_ip` มาจาก socket โดยตรง: หลัง reverse proxy ทุก request จะเห็นเป็น IP ของ proxy ซึ่งทำให้ rate limit และ rule ที่แยกตาม IP ไม่แม่น ดูทางออกใน [DEVELOPMENT.md](DEVELOPMENT.md#อยู่หลัง-reverse-proxy)
- CLI (`create-user`, `reset-password`, `create-ingest-source`, `revoke-ingest-source`) บันทึก event ด้วย IP `127.0.0.1` เสมอ
- **Log ingestion เชื่อ `source_ip` และเวลาที่ผู้ส่งบอกมา** ผู้ถือ key ที่รั่วสามารถสร้าง alert ปลอมหรือเจือจางการนับของ rule ได้ ควรใช้ key แยกต่อระบบต้นทาง และ revoke ทันทีเมื่อสงสัยว่ารั่ว
- ยังไม่มี key rotation, วันหมดอายุของ key หรือการจำกัด key ตาม IP ต้นทาง; ทำได้แค่สร้าง source ใหม่แล้ว revoke ตัวเก่า
- ยังไม่มีนโยบายลบ event เก่า (retention) key ที่รั่วจึงเพิ่มข้อมูลในฐานข้อมูลได้สูงสุดตาม rate limit (ค่าเริ่มต้น 60 request × 100 event ต่อนาที) จนกว่าจะ revoke
- ความปลอดภัยของ ingestion ผ่านเทสต์อัตโนมัติในโปรเจกต์ (ดู `backend/tests/test_ingestion.py`) แต่ยังไม่ผ่านการทดสอบเจาะระบบอิสระ

## แจ้งช่องโหว่

โปรเจกต์ยังไม่ได้ระบุช่องทางรายงานช่องโหว่ แนะนำให้เพิ่มอีเมลหรือหน้า private advisory ของ repository ไว้ที่นี่ก่อนเปิดให้คนอื่นใช้งาน
