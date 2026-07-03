'use strict';
// Backfill รูปย้อนหลัง: ดึงรูปของ record เดิมทุกอันจากกล้อง (record_pic?id=<image_path>)
// แล้วบันทึกลง images/ + อัปเดตคอลัมน์ image_file ให้ตรงกับแต่ละ record
// รัน:  node backfill-images.js
//
// กล้องเก็บรูปตาม image_path (VzIPCCap_...) — endpoint /record_pic?id=<image_path> คืน JPEG ของ record นั้นๆ

const fs = require('fs');
const path = require('path');
const config = require('./config');
const pool = require('./db/pool');
const { CameraClient, sleep } = require('./lib/camera');

const IMG_DIR = path.join(__dirname, 'images');
const cam = new CameraClient(config.camera);

(async () => {
  await cam.login();
  console.log('[backfill] login สำเร็จ');

  // record ที่มี image_path ใน raw (ดึงรูปได้) และยังไม่มีรูปจริง (หรือเป็นไฟล์ manual ชั่วคราว)
  const { rows } = await pool.query(`
    SELECT id, result_id, trigger_time,
           raw->'body'->'PlateResult'->>'image_path' AS image_path,
           image_file
    FROM plate_records
    WHERE raw->'body'->'PlateResult'->>'image_path' IS NOT NULL
      AND (image_file IS NULL OR image_file LIKE '%/manual_%')
    ORDER BY id`);

  console.log(`[backfill] ต้องดึงรูป ${rows.length} record`);
  let ok = 0, fail = 0;

  for (const r of rows) {
    try {
      const res = await cam.getBinary('/record_pic?id=' + encodeURIComponent(r.image_path));
      const isJpeg = res.status === 200 && res.buf.length > 500 && res.buf[0] === 0xff && res.buf[1] === 0xd8;
      if (!isJpeg) {
        fail++;
        console.log(`  ✗ id=${r.id} (${res.status}, ${res.buf.length}b) — รูปไม่มีแล้ว`);
        await sleep(300);
        continue;
      }
      const day = (r.trigger_time instanceof Date ? r.trigger_time.toISOString().slice(0, 10)
                                                  : String(r.trigger_time).slice(0, 10)) || 'unknown';
      const dir = path.join(IMG_DIR, day);
      fs.mkdirSync(dir, { recursive: true });
      const name = `rec${r.id}_${r.result_id}.jpg`; // deterministic ต่อ record (รันซ้ำได้)
      fs.writeFileSync(path.join(dir, name), res.buf);
      const rel = `${day}/${name}`;

      // ลบไฟล์ manual ชั่วคราวเดิม (ถ้ามี)
      if (r.image_file && r.image_file.includes('/manual_') && r.image_file !== rel) {
        try { fs.unlinkSync(path.join(IMG_DIR, r.image_file)); } catch (_) {}
      }
      await pool.query('UPDATE plate_records SET image_file=$1 WHERE id=$2', [rel, r.id]);
      ok++;
      console.log(`  ✓ id=${r.id} -> ${rel} (${res.buf.length}b)`);
    } catch (e) {
      fail++;
      console.log(`  ✗ id=${r.id} ERR ${e.message}`);
    }
    await sleep(400); // เว้นจังหวะ กัน rate-limit
  }

  console.log(`\n[backfill] เสร็จ: สำเร็จ ${ok} · ล้มเหลว ${fail}`);
  await pool.end();
})().catch((e) => {
  console.error('[backfill] fatal:', e.message);
  pool.end().finally(() => process.exit(1));
});
