-- ตาราง record ป้ายทะเบียนจากกล้อง ANPR (metadata อย่างเดียว)
CREATE TABLE IF NOT EXISTS plate_records (
    id            BIGSERIAL PRIMARY KEY,
    device_sn     TEXT,                 -- serial กล้อง (แยกได้ถ้ามีหลายตัว)
    result_id     BIGINT,               -- id นับเพิ่มของกล้อง (ใช้ dedupe)
    license       TEXT,                 -- เลขป้ายทะเบียน (รองรับอักษรลาว/ยูนิโค้ด)
    license2      TEXT,                 -- ป้ายรอง (ถ้ามี)
    plate_color   INTEGER,              -- รหัสสีป้าย
    car_color     INTEGER,              -- รหัสสีรถ
    car_brand     INTEGER,              -- รหัสยี่ห้อ
    car_type      INTEGER,              -- รหัสประเภทรถ
    event_type    INTEGER,              -- ชนิด event
    trigger_type  INTEGER,              -- ชนิดการ trigger (coil/manual/...)
    trigger_time  TIMESTAMPTZ,          -- เวลาที่จับภาพได้
    lane          INTEGER,              -- เลนถนน
    direction     INTEGER,              -- ทิศทาง
    speed         INTEGER,              -- ความเร็ว (ถ้ามี)
    is_fake_plate SMALLINT,             -- ป้ายปลอม/สงสัย
    plate_bbox    JSONB,                -- กล่องพิกัดป้าย {left,top,right,bottom}
    image_file    TEXT,                 -- path รูป snapshot (relative ใน images/)
    source        TEXT,                 -- 'push' หรือ 'poll'
    raw           JSONB,                -- payload ดิบทั้งก้อน (กันข้อมูลตกหล่น)
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- กันซ้ำ: result_id ของกล้อง reset ได้ตอน reboot จึงรวม trigger_time ด้วย
    CONSTRAINT plate_records_dedupe UNIQUE (device_sn, result_id, trigger_time)
);

CREATE INDEX IF NOT EXISTS idx_plate_records_trigger_time ON plate_records (trigger_time DESC);
CREATE INDEX IF NOT EXISTS idx_plate_records_license      ON plate_records (license);
CREATE INDEX IF NOT EXISTS idx_plate_records_device       ON plate_records (device_sn);
