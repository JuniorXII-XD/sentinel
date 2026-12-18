# Roadmap

สิ่งที่ตั้งใจทำต่อ เรียงตามความสำคัญ **ข้อ 1 (log ingestion) มีในโค้ดแล้ว แต่ยังเหลือบางส่วน** ส่วนข้อ 2–7 ยังไม่ได้ทำ เป็นแผนและข้อเสนอ ไม่ใช่ฟีเจอร์ที่มีอยู่แล้ว

| # | หัวข้อ | สถานะปัจจุบัน | เสร็จเมื่อ |
| --- | --- | --- | --- |
| 1 | **Log ingestion** (เน้นเป็นพิเศษ) | **ทำแล้ว:** API, API key ต่อ source, UI, forwarder, เทสต์ ยังเหลือ retention, การตรวจ event ที่มาช้า, key rotation | ครบข้อ "ยังเหลือ" ด้านล่างและทดสอบบน PostgreSQL |
| 2 | Detection engine | rule ทั้งหมดอยู่ในฟังก์ชัน `evaluate()` ตัวเดียว | เพิ่ม rule ใหม่ได้โดยไม่แก้ `evaluate()` และแก้ threshold ผ่าน UI ได้ |
| 3 | Rate limiting | ตัวนับอยู่ใน DB ทุก request ที่ login แล้วเขียน DB หนึ่งครั้ง | มีตัวเลขวัดจริงว่ารับผู้ใช้ได้เท่าไร และตัดสินใจแล้วว่าต้องเปลี่ยนหรือไม่ |
| 4 | MFA | ไม่มี | ผู้ใช้เปิด TOTP ได้ และ admin บังคับได้ |
| 5 | Monitoring ตัวระบบเอง | มีแค่ `GET /api/health` | ตรวจ DB ได้ และมีสัญญาณเตือนเมื่อระบบเองผิดปกติ |
| 6 | End-to-end tests บน browser จริง | มี smoke test 38 ข้อ ([ผล](evidence/latest-playwright-smoke.txt)) ที่ยังไม่อยู่ใน CI | ครอบคลุม flow หลักและ keyboard/accessibility และรันใน CI |
| 7 | Deployment verification | ยังไม่เคย build Docker และยังไม่เคยรันบน PostgreSQL ([หลักฐาน](evidence/latest-docker-attempt.txt)) | build และรันจริงบนทั้งสอง และลองกู้ข้อมูลสำรองสำเร็จ |

---

## 1. Log ingestion (ทำแล้ว: ฟีเจอร์หลัก; ยังเหลือบางส่วน)

### สถานะ

มีในโค้ดปัจจุบัน: `POST /api/ingest/events`, log source + API key (admin สร้าง/เพิกถอนได้จากหน้า Settings หรือ CLI), การกันซ้ำ, การตรวจ input รายตัว, rate limit ต่อ key, ป้าย `via <source>` ใน UI, สคริปต์ `scripts/forward_logs.py` และ migration 0004 วิธีใช้ดู [API.md](API.md#log-ingestion) โมเดลความเชื่อถือดู [SECURITY.md](SECURITY.md)

หลักฐานที่มี ([evidence/](evidence/README.md)): เทสต์ backend 137 ข้อ (ingestion 50, forwarder 11) frontend 13 ข้อ และ browser smoke 38 ข้อ ซึ่งรวมการสร้าง source, ส่ง event ด้วย key, ส่งซ้ำ, ปฏิเสธ event ผิด, revoke และตรวจว่า analyst ไม่เห็นแผงนี้ รวมถึงการรันจริง: ส่ง log SSH จำลองผ่าน forwarder เข้าเซิร์ฟเวอร์ที่รันอยู่ แล้วเกิด alert AUTH-001/AUTH-002 และอัปเกรด migration บนฐานข้อมูลที่มีข้อมูล

ยังไม่ได้ทดสอบ: บน PostgreSQL, ภาระเมื่อมี event ปริมาณมาก, และกับ log จากระบบจริงที่ไม่ใช่ข้อมูลจำลอง

### คำถามเดิม 4 ข้อ ตัดสินใจอย่างไร

| คำถาม | ที่เลือกไว้ | หมายเหตุ |
| --- | --- | --- |
| เชื่อ `source_ip` ที่ผู้ส่งบอกแค่ไหน | **เชื่อทั้งหมด** | ระบุในเอกสารและในหน้า Settings ผู้ถือ key ปลอม alert ได้ จึงให้ key แยกต่อระบบและ revoke ได้ |
| IP/บัญชีจากหลายระบบใช้ namespace เดียวกันไหม | **ใช่ นับรวมกันใน scope live** | แลกกับความเรียบง่าย ถ้าต้องการแยกต่อ source ดูข้อ "ยังเหลือ" |
| เก็บ event นานแค่ไหน | **ยังไม่ตัดสินใจ ไม่มี retention** | เป็นความเสี่ยงที่รู้อยู่ (ดูด้านล่าง) |
| รองรับ log รูปแบบใด | **JSON ตามสัญญาของ API + ตัวแปลง sshd หนึ่งแบบ** | ระบบอื่นต้องเขียน adapter เอง หรือเพิ่มรูปแบบใน forwarder |

### ยังเหลือ (เรียงตามความสำคัญ)

1. **Retention:** ยังไม่มีการลบ event เก่า key ที่รั่วหรือระบบที่ส่งถี่จะทำให้ตารางโตต่อเนื่อง ขอบเขตบนต่อ key คือ 60 request × 100 event ต่อนาทีตามค่าเริ่มต้น เสร็จเมื่อ: มีคำสั่ง/งานลบตามอายุที่ตั้งได้ และมีเทสต์
2. **Late-event re-evaluation:** event ที่มาช้ากว่า event ที่ประมวลผลไปแล้วใน request ก่อนหน้า ถูกเก็บแต่ rule ไม่ย้อนตรวจ (ภายใน batch เดียวกันเรียงเวลาให้แล้ว) มีเทสต์ที่บันทึกพฤติกรรมนี้ไว้ เสร็จเมื่อ: rule ที่ได้รับผลกระทบตรวจซ้ำ หรือตัดสินใจว่ายอมรับและเขียนไว้เป็นข้อกำหนดของผู้ส่ง
3. **Key rotation และวันหมดอายุของ key:** ตอนนี้ทำได้แค่สร้าง source ใหม่แล้ว revoke ตัวเก่า
4. **การจำกัด rule ตาม source:** เช่น เปิดเฉพาะ AUTH-001 กับ source นี้ หรือกำหนดเวลางานต่อ source สำหรับ AUTH-004
5. **รูปแบบ log เพิ่ม:** nginx/Apache access log, ตัวรับ syslog และ adapter สำหรับ IdP ที่นิยม
6. **ไม่รับ `ACCESS-001`:** rule นี้ผูกกับผู้ใช้ของ SENTINEL ถ้าต้องการให้ระบบภายนอกก่อน alert ลักษณะนี้ ต้องออกแบบเงื่อนไขใหม่

---

## 2. Detection engine

ตอนนี้ rule ทุกข้อถูกเขียนต่อกันใน `evaluate()` และมีฟังก์ชันเก่า `detect_repeated_failures()` ค้างไว้เพื่อความเข้ากันได้

- แยกแต่ละ rule เป็นหน่วยของตัวเอง (ฟังก์ชันหรือคลาสที่ลงทะเบียนใน registry) โดยมีชนิด event ที่สนใจ, เงื่อนไข, subject และ evidence ของตัวเอง
- ให้ `evaluate()` เหลือหน้าที่วนตาม registry แล้วเรียก `make_alert()`
- แก้ threshold/window/พารามิเตอร์ผ่าน UI ได้ โดย validate ตามข้อจำกัดเดียวกับ CHECK constraint ในฐานข้อมูล และบันทึก audit event
- เทสต์เดิมใน `test_engine.py` และ `test_detection.py` ต้องผ่านโดยไม่แก้ เพื่อยืนยันว่าพฤติกรรมไม่เปลี่ยน
- แก้เอกสารตัวอย่าง demo ให้ตรง: scenario `spray_pattern` ทำให้ AUTH-001 เด้งด้วย (พลาด 6 ครั้งใน 30 วินาทีจาก IP เดียว)

## 3. Rate limiting และภาระฐานข้อมูล

ทุก request ที่ login แล้วเขียน `rate_buckets` หนึ่งครั้ง เพื่อให้ตัวนับใช้ร่วมกันหลาย worker ได้ ซึ่งเป็นคอขวดที่ `PHASE_LOG.md` ระบุไว้สำหรับ SQLite

- วัดก่อนแก้: load test (เช่น k6 หรือ Locust) เทียบ SQLite กับ PostgreSQL ที่จำนวนผู้ใช้พร้อมกันหลายระดับ บันทึก request/วินาทีและ latency
- ตัวเลือกถ้าจำเป็น: ลดความถี่เขียนต่อผู้ใช้ (เช่น นับเป็นกลุ่ม), ย้ายตัวนับ API ไปหน่วยความจำ/Redis แต่คง rate limit ของ login ไว้ใน DB
- ตัดสินใจจากตัวเลข ไม่ใช่เดา และบันทึกผลใน `docs/evidence/`

## 4. MFA

- TOTP (เช่น `pyotp`): ลงทะเบียนด้วย QR, ยืนยันรหัสก่อนเปิดใช้, รหัสกู้คืนแบบใช้ครั้งเดียว
- เก็บ secret แบบเข้ารหัสในฐานข้อมูล (ต้องมีกุญแจใน environment) และไม่ log
- จำกัดจำนวนครั้งที่ลองรหัส MFA และบันทึก event ใหม่ (เช่น `mfa_failed`) เพื่อให้ rule ตรวจจับได้
- ตัวเลือกบังคับ MFA ต่อ role และขั้นตอนกู้บัญชีเมื่อ admin คนสุดท้ายทำอุปกรณ์หาย (ผ่าน CLI)

## 5. Monitoring ตัวระบบเอง

- `GET /api/health` ตอนนี้ตอบ `ok` เสมอแม้ฐานข้อมูลล่ม เพิ่ม endpoint แบบ readiness ที่ลอง query ฐานข้อมูลจริง
- นับและเปิดเผยตัวชี้วัดพื้นฐาน (จำนวน request/error, เวลา evaluate, ขนาดตาราง)
- สัญญาณเตือนตัวระบบเอง เช่น rule engine ล้มเหลว, ไม่มี event เข้ามานานผิดปกติ (หลังมี ingestion), migration ไม่ตรง
- log แบบมีโครงสร้าง เพื่อเชื่อมกับเครื่องมือภายนอกได้

## 6. End-to-end tests บน browser จริง

- ย้าย `scripts/qa/playwright_smoke.js` เข้า CI และเพิ่ม flow ที่ยังไม่ทดสอบ: ค้นหา/กรอง event, เปลี่ยนสถานะ alert พร้อมโน้ตและ 409 จากหน้าเว็บ, session หมดอายุ
- เพิ่ม keyboard navigation, สแกน accessibility อัตโนมัติ (เช่น axe), และ Firefox/WebKit
- ส่วนที่ไม่ควรเชื่อแค่เครื่องมืออัตโนมัติ (screen reader, อุปกรณ์จริง) ยังต้องทำมือตาม [MANUAL_QA.md](MANUAL_QA.md)

## 7. Deployment verification

- build image ด้วย `docker compose up --build` บนเครื่องที่ดึง base image ได้ แล้วเก็บผลลง `docs/evidence/` (ตอนนี้ [ยังยืนยันไม่ได้](evidence/latest-docker-attempt.txt))
- รัน `pytest` ทั้งชุดกับ PostgreSQL จริง (`DATABASE_URL=postgresql+psycopg://...`) และเพิ่ม service PostgreSQL ใน compose สำหรับทดสอบ
- ซ้อมสำรองและกู้คืนฐานข้อมูลหนึ่งรอบ
- ทดสอบการวางหลัง reverse proxy และตัวเลือกอ่าน IP จริง (ดู [DEVELOPMENT.md](DEVELOPMENT.md#อยู่หลัง-reverse-proxy))
