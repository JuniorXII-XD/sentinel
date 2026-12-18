# Detection rules

SENTINEL มี rule ติดตั้งมาให้ 5 ข้อ ถูก seed ลงตาราง `detection_rules` อัตโนมัติตอนแอปเริ่มทำงาน (และตอนรันคำสั่งใดก็ได้ใน `python -m app.cli`) ค่าเริ่มต้นกำหนดใน `backend/app/services/detection.py` (ตัวแปร `RULES` และ `RULE_PARAMETERS`)

ผ่าน UI/API แก้ได้เฉพาะ **เปิด/ปิด** rule ส่วน threshold และ window ปรับได้โดยแก้ค่าในตาราง `detection_rules` โดยตรง

## สรุป

| Rule | ชื่อ | Severity | Threshold | Window | เงื่อนไขเพิ่มเติม |
| --- | --- | --- | --- | --- | --- |
| `AUTH-001` | Repeated login failures | high | 5 ครั้ง | 60 วินาที | IP เดียวกัน |
| `AUTH-002` | Password spraying pattern | high | 5 บัญชี | 300 วินาที | IP เดียวกัน, แต่ละบัญชีพลาดไม่เกิน 2 ครั้ง |
| `AUTH-003` | Multiple-account failure cluster | medium | 10 ครั้ง | 300 วินาที | ทั้ง workspace, ≥ 3 บัญชี และ ≥ 2 IP |
| `ACCESS-001` | Restricted privilege access | critical | 1 | 300 วินาที | ผู้ใช้ที่ login แล้วเรียก endpoint ของ admin |
| `AUTH-004` | Unusual login time | low | 1 | 3600 วินาที | login สำเร็จนอก `WORK_START`–`WORK_END` (ตาม `TIMEZONE`) |

## รายละเอียดแต่ละ rule

**AUTH-001 — Repeated login failures** (brute force)
ทำงานเมื่อมี `login_failed` ใหม่ ดู `login_failed` จาก IP เดียวกันภายใน window ถ้านับได้ตั้งแต่ threshold ขึ้นไปสร้าง alert โดย subject คือ IP นั้น

**AUTH-002 — Password spraying**
ดู `login_failed` จาก IP เดียวกันใน 300 วินาที นับจำนวนบัญชีที่แตกต่างกัน ถ้าตั้งแต่ 5 บัญชีขึ้นไป และไม่มีบัญชีไหนถูกลองเกิน `max_attempts_per_account` (2) แปลว่าเป็นการไล่ลองรหัสเดียวข้ามหลายบัญชีมากกว่าการเดารหัสบัญชีเดียว Subject คือ IP

**AUTH-003 — Multiple-account failure cluster**
ไม่แยกตาม IP ดู `login_failed` ทั้ง workspace ใน 300 วินาที ต้องมีอย่างน้อย 10 ครั้ง จาก ≥ 3 บัญชี และ ≥ 2 IP (`min_accounts`, `min_source_ips`) subject เป็น `workspace` จับการโจมตีแบบกระจายหลายแหล่ง

**ACCESS-001 — Restricted privilege access**
เกิดเมื่อมี `unauthorized_access` ที่ผูกกับผู้ใช้จริง (`user_id` ไม่ว่าง) คือคน login แล้ว (เช่น analyst) พยายามเรียก endpoint เฉพาะ admin Subject คือ `user:<id>` ส่วนการเรียก API โดยไม่ได้ login จะถูกบันทึกเป็น event แต่ **ไม่** สร้าง alert จาก rule นี้

**AUTH-004 — Unusual login time**
เมื่อ `login_success` เกิดขึ้น แปลงเวลาเป็น `TIMEZONE` ถ้าชั่วโมงไม่อยู่ใน `[WORK_START, WORK_END)` สร้าง alert ค่าเริ่มต้นคือก่อน 07:00 หรือตั้งแต่ 22:00 เป็นต้นไป (เวลาไทย) subject คือชื่อบัญชี

## การ dedup และหลักฐาน

- ก่อนสร้าง alert ใหม่ ระบบหา alert ของ rule + subject + `is_demo` เดียวกันที่สร้างภายใน window ล่าสุด ถ้ามี จะ **เพิ่ม evidence เข้า alert เดิม** แทนที่จะสร้างใหม่
- มี `dedup_key` แบบ unique (`rule:is_demo:subject:time-bucket`) กัน race condition ของ request พร้อมกัน
- Evidence ต่อ alert สูงสุด 200 event และการค้นย้อนหลังเพื่อตรวจ rule ดึงไม่เกิน 1,000 event
- Alert ใหม่เริ่มที่สถานะ `open` พร้อม history แถวแรก ข้อความอธิบายระบุชัดว่าเป็น "สัญญาณที่ต้องตรวจสอบ ไม่ใช่การยืนยันว่าเป็นการโจมตี"

## ชุดข้อมูลจำลอง (`seed-demo`)

สร้าง event ของ 7 วัน ได้แก่ login สำเร็จ baseline และสถานการณ์ที่ตั้งใจให้ rule ทำงานครบ

| Scenario | event | Rule ที่ควรเด้ง |
| --- | --- | --- |
| `repeated_failures` | 7 ครั้งจาก 192.0.2.42 ภายใน 30 วินาที | AUTH-001 |
| `spray_pattern` | 6 บัญชีจาก 198.51.100.24 | AUTH-002 (และ AUTH-001 ด้วย เพราะ 6 ครั้งอยู่ในหน้าต่างสั้นพอจนถึง threshold ของ AUTH-001) |
| `account_cluster` | 10 ครั้ง, 4 บัญชี, 3 IP | AUTH-003 |
| `restricted_access` | `unauthorized_access` ของ admin ที่ seed | ACCESS-001 |
| `unusual_hour` | login 02:10 เวลาท้องถิ่น | AUTH-004 |

ตัวอย่างผลลัพธ์จริงอยู่ที่ [sample-reports/](sample-reports) (215 event, 6 alert)

## Rule กับ event ที่รับจากระบบภายนอก

event ที่ส่งผ่าน `POST /api/ingest/events` ถูกตรวจด้วย rule ชุดเดียวกัน (ดู [API.md](API.md#log-ingestion)) มีข้อควรรู้ดังนี้

| Rule | ผลกับ event ที่ส่งเข้ามา |
| --- | --- |
| `AUTH-001`, `AUTH-002`, `AUTH-003` | ทำงานได้ตามปกติจาก `login_failed` โดยนับด้วย `source_ip` และ `account` ที่ผู้ส่งบอก |
| `AUTH-004` | ทำงานได้จาก `login_success` โดยใช้ `WORK_START`–`WORK_END` และ `TIMEZONE` **ของ SENTINEL** (ตั้งต่อ source ไม่ได้) |
| `ACCESS-001` | **ไม่ทำงาน** เพราะต้องรู้ว่าเป็นผู้ใช้ของ SENTINEL คนไหนที่เรียก endpoint ของ admin และ event ที่ส่งเข้ามาไม่มี `user_id` |

ผลของ rule นับ event จากทุก source รวมกันใน scope live ถ้า IP เดียวกันล้มเหลวที่สอง source การนับจะรวมกัน และ alert เก็บชื่อ source ไว้ในหลักฐาน (evidence) ให้ดูย้อนหลัง ส่วนเวลาที่ใช้คือ `occurred_at` ที่ผู้ส่งบอก (แปลงเป็น UTC) event ใน batch เดียวกันถูกเรียงตามเวลาก่อนประมวลผล แต่ event ที่มาช้าข้าม request จะไม่ทำให้ rule ย้อนกลับไปสร้าง alert ที่พลาดไปแล้ว (มีเทสต์ที่ระบุข้อจำกัดนี้ไว้ใน `test_ingestion.py`)

## เพิ่ม rule ใหม่

1. เพิ่มแถวใน `RULES` (และ `RULE_PARAMETERS` ถ้าต้องมีพารามิเตอร์) ใน `services/detection.py`
2. เพิ่มเงื่อนไขใน `evaluate()` ให้เรียก `make_alert(db, rule, event, subject, evidence)` เมื่อเข้าเงื่อนไข
3. ถ้าต้องใช้ชนิด event ใหม่ ให้เพิ่มใน tuple ที่ต้นฟังก์ชัน `evaluate()` ด้วย
4. ถ้าต้องการคอลัมน์พารามิเตอร์ใหม่ ให้เพิ่มใน model และเขียน Alembic migration
5. เขียนเทสต์ใน `backend/tests/test_engine.py`

`seed_rules` เพิ่มเฉพาะ rule ที่ยังไม่มีในฐานข้อมูล จึงไม่ทับค่าที่ปรับไว้แล้ว
