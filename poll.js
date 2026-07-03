'use strict';
// โหมด POLLING: ดึง record ล่าสุดจากกล้องเป็นรอบๆ แล้วบันทึกลง PostgreSQL
// ข้อดี: ไม่ต้องแก้ network (เครื่องเราต่อออกไปหากล้อง) — ใช้ได้ทันที
// รัน:  node poll.js   (หรือ npm run poll)

const fs = require('fs');
const path = require('path');
const config = require('./config');
const pool = require('./db/pool');
const { CameraClient, sleep } = require('./lib/camera');
const { mapPlateResult, insertRecord } = require('./lib/record');

const cam = new CameraClient(config.camera);
const IMG_DIR = path.join(__dirname, 'images');
let lastId = 0;
let running = true;

// ดาวน์โหลด snapshot ภาพเต็มของ record ล่าสุด แล้วบันทึกลง images/<YYYY-MM-DD>/
// คืน path แบบ relative (เก็บใน DB) หรือ null ถ้าดึงไม่ได้
async function saveSnapshot(rec) {
  try {
    const buf = await cam.getSnapshot();
    if (!buf) return null;
    const day = (rec.trigger_time || '').slice(0, 10) || 'unknown';
    const dir = path.join(IMG_DIR, day);
    fs.mkdirSync(dir, { recursive: true });
    const name = `${rec.result_id}_${Date.now()}.jpg`;
    fs.writeFileSync(path.join(dir, name), buf);
    return `${day}/${name}`; // relative path
  } catch (e) {
    console.warn('[poll] บันทึกรูปล้มเหลว:', e.message);
    return null;
  }
}

async function tick() {
  const json = await cam.getLatestResult(lastId);
  if (json.state !== 200 || !json.body || !json.body.result_id) return;

  const rid = json.body.result_id;
  if (rid === lastId) return; // ยังเป็น record เดิม
  lastId = rid;

  if (!json.body.PlateResult) return;
  const rec = mapPlateResult(json, 'poll');
  rec.image_file = await saveSnapshot(rec); // ดึงรูปทันที (มีชั่วคราวบนกล้อง)
  const id = await insertRecord(pool, rec);
  if (id) {
    console.log(`[poll] +บันทึก id=${id} result_id=${rid} ป้าย="${rec.license}" รูป=${rec.image_file || 'ไม่มี'}`);
  } else if (rec.image_file) {
    // record ซ้ำ -> ลบรูปที่เพิ่งเซฟทิ้ง กันขยะ
    try { fs.unlinkSync(path.join(IMG_DIR, rec.image_file)); } catch (_) {}
  }
}

async function main() {
  console.log(`[poll] เชื่อมต่อกล้อง ${config.camera.host} ...`);
  // login แบบ retry — กล้อง remote อาจ timeout ชั่วคราว ไม่ควรตายทั้ง service
  let wait = 3000;
  while (running) {
    try {
      await cam.login();
      break;
    } catch (e) {
      console.warn(`[poll] login ล้มเหลว: ${e.message} — ลองใหม่ใน ${wait}ms`);
      await sleep(wait);
      wait = Math.min(wait * 2, 30000);
    }
  }
  console.log('[poll] login สำเร็จ — เริ่ม polling ทุก', config.poll.intervalMs, 'ms');

  let backoff = config.poll.intervalMs;
  while (running) {
    try {
      await tick();
      backoff = config.poll.intervalMs; // สำเร็จ -> reset
    } catch (e) {
      // กล้อง rate-limit / เน็ตหลุด -> ถอยแบบ exponential (สูงสุด 30 วิ)
      backoff = Math.min(backoff * 2, 30000);
      console.warn(`[poll] error: ${e.message} — ถอย ${backoff}ms`);
    }
    await sleep(backoff);
  }
}

function shutdown() {
  running = false;
  console.log('\n[poll] กำลังปิด...');
  pool.end().finally(() => process.exit(0));
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

main().catch((e) => {
  console.error('[poll] fatal:', e.message);
  pool.end().finally(() => process.exit(1));
});
