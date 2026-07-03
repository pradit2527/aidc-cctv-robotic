'use strict';
// แปลง PlateResult JSON (จาก ivs_result.php หรือ push) -> คอลัมน์ DB แล้ว insert แบบกันซ้ำ

function pick(obj, ...keys) {
  for (const k of keys) {
    if (obj && obj[k] !== undefined && obj[k] !== null) return obj[k];
  }
  return null;
}

// รับ envelope { body:{ PlateResult, result_id, sn } } หรือ PlateResult ตรงๆ
function mapPlateResult(envelope, source) {
  const body = envelope && envelope.body ? envelope.body : envelope || {};
  const pr = body.PlateResult || body.plate_result || body || {};
  const brand = pr.car_brand || {};
  const firstPlate = Array.isArray(pr.plate) && pr.plate.length ? pr.plate[0] : {};

  const bbox = {
    left: pick(pr, 'plate_left') ?? firstPlate.plate_left,
    top: pick(pr, 'plate_top') ?? firstPlate.plate_top,
    right: pick(pr, 'plate_right') ?? firstPlate.plate_right,
    bottom: pick(pr, 'plate_bottom') ?? firstPlate.plate_bottom,
  };
  const hasBbox = Object.values(bbox).some((v) => v !== undefined && v !== null);

  const triggerTimeStr = pick(pr, 'trigger_time'); // "YYYY-MM-DD HH:MM:SS" (เวลาท้องถิ่นกล้อง)

  return {
    device_sn: pick(body, 'sn') || pick(pr, 'sn'),
    result_id: pick(body, 'result_id') ?? pick(pr, 'uId'),
    license: pick(pr, 'license') || firstPlate.license || null,
    license2: pick(pr, 'license2') || null,
    plate_color: pick(pr, 'color') ?? firstPlate.color ?? null,
    car_color: pick(pr, 'car_color'),
    car_brand: pick(brand, 'brand'),
    car_type: pick(brand, 'type') ?? pick(pr, 'nType'),
    event_type: pr.record_info ? pick(pr.record_info, 'event_type') : pick(pr, 'event_type'),
    trigger_type: pick(pr, 'uBitsTrigType', 'trigger'),
    trigger_time: triggerTimeStr,
    lane: pick(pr, 'lane_line', 'lane'),
    direction: pick(pr, 'direction'),
    speed: pick(pr, 'speed'),
    is_fake_plate: pick(pr, 'is_fake_plate'),
    plate_bbox: hasBbox ? bbox : null,
    image_file: null, // เติมภายหลังโดย collector หลังบันทึกรูป
    source,
    raw: envelope,
  };
}

const INSERT_SQL = `
INSERT INTO plate_records
  (device_sn, result_id, license, license2, plate_color, car_color, car_brand, car_type,
   event_type, trigger_type, trigger_time, lane, direction, speed, is_fake_plate,
   plate_bbox, image_file, source, raw)
VALUES
  ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19)
ON CONFLICT ON CONSTRAINT plate_records_dedupe DO NOTHING
RETURNING id`;

async function insertRecord(pool, rec) {
  const vals = [
    rec.device_sn,
    rec.result_id,
    rec.license,
    rec.license2,
    rec.plate_color,
    rec.car_color,
    rec.car_brand,
    rec.car_type,
    rec.event_type,
    rec.trigger_type,
    rec.trigger_time,
    rec.lane,
    rec.direction,
    rec.speed,
    rec.is_fake_plate,
    rec.plate_bbox ? JSON.stringify(rec.plate_bbox) : null,
    rec.image_file,
    rec.source,
    rec.raw ? JSON.stringify(rec.raw) : null,
  ];
  const res = await pool.query(INSERT_SQL, vals);
  return res.rowCount > 0 ? res.rows[0].id : null; // null = ซ้ำ (ข้าม)
}

module.exports = { mapPlateResult, insertRecord };
