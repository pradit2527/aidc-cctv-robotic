# cctv-log — ANPR License-Plate Collector → PostgreSQL

ดึงข้อมูล record ป้ายทะเบียนรถจากกล้อง **Tiandy (天地伟业) ANPR** ที่ `202.137.144.231`
มาบันทึกลง **PostgreSQL** ในเครื่อง (metadata อย่างเดียว ไม่เก็บรูป)

## ระบบทำงานยังไง

กล้องตัวนี้เป็น ANPR อ่านป้ายทะเบียน (รองรับป้ายลาว เช่น `ບວ3838`) เว็บของมันใช้:
- **Login**: `POST /login.php` body = `AES-CTR("user:pass", key="天天")` → cookie `sessionID`
- **Record**: `GET /ivs_result.php {result_id}` → JSON ป้าย/เวลา/สี/พิกัด/serial

รองรับ 2 โหมดการเก็บ:

| โหมด | ไฟล์ | ทิศทาง | ต้องแก้ network? | สถานะ |
|------|------|--------|------------------|--------|
| **Polling** | `poll.js` | เรา → กล้อง | ไม่ต้อง | ✅ พิสูจน์แล้ว ใช้ได้เลย |
| **Push** | `push-server.js` | กล้อง → เรา | ต้อง (public IP/port forward) | ⚠️ receiver พร้อม, ต้อง verify config กล้อง |

> Push ดีกว่าตรง real-time + ไม่พลาด record แต่กล้อง (IP public) ต้องยิงเข้ามาที่เครื่องเราได้
> ถ้าเครื่องอยู่หลัง NAT ไม่มี public IP ให้ใช้ **Polling** แทน (ได้ผลเหมือนกัน แค่หน่วง ~1 วิ)

## ติดตั้ง

```bash
cd D:\cctv-log
npm install
copy .env.example .env      # แล้วแก้ค่า PostgreSQL + กล้อง ใน .env
node db/init.js             # สร้างตาราง plate_records
node test-camera.js         # ทดสอบเชื่อมต่อกล้อง (login + ดึง 1 record)
```

## รัน

**โหมด Polling (แนะนำให้เริ่มด้วยอันนี้):**
```bash
node poll.js
```

**โหมด Push:**
```bash
node configure-push.js         # 1) อ่าน config กล้อง + ดู payload ที่จะตั้ง (ยังไม่แก้)
# ตั้ง PUSH_PUBLIC_URL ใน .env ให้เป็น URL ที่กล้องเข้าถึงเครื่องนี้ได้
node configure-push.js --apply # 2) สั่งกล้องให้ push มาหาเรา
node push-server.js            # 3) เปิด server รอรับ
```

## เว็บแสดงผล (Python / Flask) — `webapp/`

Dashboard แสดง record ป้ายทะเบียนแบบ **realtime**: การ์ด LIVE (คันล่าสุด) + สถิติ + ตัวกรอง (ป้าย/ช่วงเวลา) + ตาราง + เปลี่ยนหน้า

**2 แท็บ:**
- **ພາບລວມ (Dashboard)** — การ์ด LIVE + สถิติ (ทั้งหมด/วันนี้/ชั่วโมงนี้/ป้ายไม่ซ้ำ) + กราฟจำนวนรถต่อชั่วโมง + กราฟ 7 วัน + โดนัทสัดส่วนสีป้าย + ป้ายที่พบบ่อย + รถล่าสุด (กราฟทำด้วย SVG/CSS เอง ไม่พึ่ง CDN)
- **ລາຍການ (Records)** — ตารางค้นหา/กรอง/แบ่งหน้า พร้อม **รูป thumbnail**

**รูปภาพ:** collector ดึงภาพเต็มจากกล้อง (`/snapshot/last_ivs_result.jpg`) ทุกครั้งที่จับรถได้ เซฟลง `images/<วันที่>/`
เว็บแสดง thumbnail หน้าข้อมูล (ตาราง/hero/การ์ดล่าสุด) กดเข้าไปดู **รูปใหญ่ (lightbox)** ได้ — เห็นทั้งภาพเต็ม + ภาพครอปป้ายทะเบียน
Flask ย่อ/ครอปรูปด้วย Pillow (`/thumb`, `/plate`) แล้ว cache ไว้ที่ `images/.cache/`

**Backfill รูปย้อนหลัง:** record เดิมดึงรูปย้อนหลังได้จากกล้อง — endpoint `record_pic?id=<image_path>` คืนรูปของ record นั้นๆ (กล้องเก็บไว้ตราบเท่าที่ยังไม่ถูกเขียนทับ)
```bash
node backfill-images.js   # ดึงรูปให้ record ที่ยังไม่มีรูป แล้วจับคู่ให้ถูกต้อง
```

**Realtime ทำงานยังไง:** เบราว์เซอร์เปิด **SSE** (`/api/stream`) พอ `poll.js` บันทึก record ใหม่ลง DB
เซิร์ฟเวอร์จะ push ไปที่เบราว์เซอร์ทันที (~1 วิ) → การ์ด LIVE อัปเดต + แถวใหม่เด้งบนสุดพร้อมไฮไลต์
ไม่ต้องรีเฟรชหน้า (มุมขวาบนขึ้น "เชื่อมต่อสด (realtime)")

ใช้ **Tailwind CSS** (build เป็นไฟล์ static ในเครื่อง ไม่พึ่ง CDN) — ธีมกระจก indigo/violet

```bash
cd D:\cctv-log\webapp
npm install                 # ครั้งแรก (ติดตั้ง Tailwind สำหรับ build CSS)
npm run build:css           # build static/app.css (รันซ้ำเมื่อแก้ไฟล์ templates)
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt   # ครั้งแรก
venv\Scripts\python app.py                               # เปิด http://localhost:8090
```

- แก้ดีไซน์ที่ `templates/index.html` (Tailwind utility classes) + `static/src.css` (คลาส component)
  แล้วรัน `npm run build:css` (หรือ `npm run watch:css` ให้ build อัตโนมัติ)
- อ่านการเชื่อมต่อจาก `../.env` (ตัวเดียวกับ collector) หรือ `DATABASE_URL` — self-contained ไม่พึ่ง internet/CDN

### รันทั้งระบบ (2 หน้าต่าง)
```bash
# หน้าต่าง 1 — เก็บข้อมูล (collector)
cd D:\cctv-log && node poll.js
# หน้าต่าง 2 — เว็บแสดงผล
cd D:\cctv-log\webapp && venv\Scripts\python app.py
```
record ใหม่จากกล้องจะเด้งขึ้นหน้าเว็บเอง **ทันที** (realtime ผ่าน SSE) — ไม่ต้องรีเฟรช

## นับจำนวนคน (People Counting) — `counter/`

นับคนเดินผ่านกล้อง Dahua ล็อบบี้ (`10.0.99.55` ผ่าน RTSP) ด้วย **YOLO + ByteTrack + เส้นนับ**
รันใน
 venv ของ yoloe (มี cv2/ultralytics/torch + GPU):
```bash
# ดูตำแหน่งเส้นนับก่อน (ปรับได้ที่ counter/config.json)
D:/yoloe/venv/Scripts/python.exe counter/preview_lines.py   # -> counter/preview.jpg
# รัน service นับคน (นับ 2 เส้น เข้า/ออก + occupancy + ทำภาพ live)
D:/yoloe/venv/Scripts/python.exe counter/count_people.py
```
- เก็บลง `people_events` (แต่ละครั้งที่ข้ามเส้น) + `people_live` (จำนวนคนในพื้นที่ตอนนี้)
- ดูผลที่แท็บ **👥 ນັບຄົນ (People)** บนเว็บ: การ์ดสถิติ + ภาพสด (มีกล่อง/เส้น/ตัวเลข) + เข้า-ออกแยกเส้น + กราฟรายชั่วโมง
- ปรับตำแหน่งเส้น/กล้อง/โมเดล ที่ `counter/config.json` (พิกัดเส้นเป็นสัดส่วน 0–1)

## ตาราง `plate_records`

ดู `db/schema.sql` — คอลัมน์หลัก: `license` (เลขป้าย), `trigger_time` (เวลา), `plate_color`,
`car_color`, `event_type`, `device_sn`, `result_id` (กันซ้ำด้วย UNIQUE(device_sn,result_id)),
`plate_bbox` (พิกัด), `raw` (payload ดิบทั้งก้อน เผื่อ map field เพิ่มภายหลัง), `source` (`poll`/`push`)

 query ล่าสุด:
```sql
SELECT trigger_time, license, plate_color, car_color, source
FROM plate_records ORDER BY trigger_time DESC LIMIT 50;
```

## หมายเหตุ / ข้อควรระวัง

- **กล้อง rate-limit**: ถ้ายิง request ถี่เกินไป กล้องจะ refuse ชั่วคราว (ECONNREFUSED) — collector มี
  backoff + auto-relogin ให้แล้ว
- **session หมดอายุ**: กล้องคืนหน้า HTML "TimeOut PleaseRelogging" → client จะ login ใหม่อัตโนมัติ
- **encoding**: DB ต่อด้วย UTF8 เพื่อให้ป้ายภาษาลาวเก็บถูกต้อง
- ไฟล์ `raw/` เก็บ payload push ดิบไว้ debug (ปิดได้ด้วย `DUMP_RAW=0`)
- ค่า config ทั้งหมดอยู่ใน `.env` (ห้าม commit — มี password)
