'use strict';
// โหมด PUSH: เปิด HTTP server รอรับ event ที่กล้อง POST เข้ามา แล้วบันทึกลง PostgreSQL
// ข้อดี: real-time, ไม่พลาด record, ไม่ต้อง poll
// เงื่อนไข: กล้องต้องเข้าถึงเครื่องนี้ได้ (public IP / port forward)
// รัน:  node push-server.js   (หรือ npm run push)

const http = require('http');
const fs = require('fs');
const path = require('path');
const config = require('./config');
const pool = require('./db/pool');
const { mapPlateResult, insertRecord } = require('./lib/record');

const RAW_DIR = path.join(__dirname, 'raw');
if (config.dumpRaw && !fs.existsSync(RAW_DIR)) fs.mkdirSync(RAW_DIR, { recursive: true });

let seq = 0;

function dumpRaw(buf, ctype) {
  if (!config.dumpRaw) return;
  seq += 1;
  const ts = new Date().toISOString().replace(/[:.]/g, '-');
  const ext = /json/i.test(ctype || '') ? 'json' : 'bin';
  try {
    fs.writeFileSync(path.join(RAW_DIR, `push-${ts}-${seq}.${ext}`), buf);
  } catch (e) {
    console.warn('[push] dump raw ล้มเหลว:', e.message);
  }
}

// กล้องอาจส่ง JSON ตรงๆ หรือห่อใน multipart (JSON + รูป). เราสนใจเฉพาะ metadata (JSON)
function extractJson(buf, ctype) {
  const text = buf.toString('utf8');
  // multipart: ดึงก้อน JSON ก้อนแรกที่เจอ
  if (/multipart/i.test(ctype || '') || text.indexOf('{') > 0) {
    const start = text.indexOf('{');
    const end = text.lastIndexOf('}');
    if (start !== -1 && end !== -1 && end > start) {
      const candidate = text.slice(start, end + 1);
      try {
        return JSON.parse(candidate);
      } catch (_) {
        /* ตกไป */
      }
    }
  }
  try {
    return JSON.parse(text);
  } catch (_) {
    return null;
  }
}

const server = http.createServer((req, res) => {
  if (req.method !== 'POST') {
    res.writeHead(200, { 'Content-Type': 'text/plain' });
    res.end('cctv-log push endpoint OK');
    return;
  }
  const chunks = [];
  req.on('data', (d) => chunks.push(d));
  req.on('end', async () => {
    const buf = Buffer.concat(chunks);
    const ctype = req.headers['content-type'] || '';
    dumpRaw(buf, ctype);

    // ตอบกล้องก่อนเสมอ (กล้องหลายรุ่นจะ retry ถ้าไม่ได้ 200 ทันที)
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end('{"state":200,"msg":"ok"}');

    try {
      const json = extractJson(buf, ctype);
      if (!json) {
        console.warn(`[push] payload ไม่ใช่ JSON (${buf.length}b, ${ctype}) — เก็บ raw ไว้แล้ว`);
        return;
      }
      const rec = mapPlateResult(json, 'push');
      if (!rec.license && rec.result_id == null) {
        console.log('[push] ได้ payload แต่ไม่พบ field ป้าย/result_id — ดู raw/ เพื่อ map เพิ่ม');
        return;
      }
      const id = await insertRecord(pool, rec);
      if (id) {
        console.log(`[push] +บันทึก id=${id} ป้าย="${rec.license}" เวลา=${rec.trigger_time}`);
      } else {
        console.log(`[push] ซ้ำ (ข้าม) ป้าย="${rec.license}" result_id=${rec.result_id}`);
      }
    } catch (e) {
      console.error('[push] ประมวลผล payload ล้มเหลว:', e.message);
    }
  });
});

server.listen(config.push.listenPort, config.push.listenHost, () => {
  console.log(
    `[push] รอรับ event ที่ http://${config.push.listenHost}:${config.push.listenPort}${config.push.path}`
  );
  if (config.dumpRaw) console.log(`[push] เก็บ raw payload ที่ ${RAW_DIR}`);
  console.log('[push] ถ้ายังไม่เคยเห็น payload จริง ให้รัน configure-push.js เพื่อสั่งกล้องยิงมา');
});

function shutdown() {
  console.log('\n[push] กำลังปิด...');
  server.close();
  pool.end().finally(() => process.exit(0));
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
