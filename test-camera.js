'use strict';
// ทดสอบการเชื่อมต่อกล้อง: login + ดึง record ล่าสุด 1 อัน (ไม่แตะ DB)
// รัน:  node test-camera.js
const config = require('./config');
const { CameraClient } = require('./lib/camera');
const { mapPlateResult } = require('./lib/record');

(async () => {
  const cam = new CameraClient(config.camera);
  console.log(`[test] login ${config.camera.host}:${config.camera.port} as ${config.camera.user} ...`);
  await cam.login();
  console.log('[test] ✓ login สำเร็จ, cookie =', cam.cookie);

  const json = await cam.getLatestResult(0);
  console.log('[test] ✓ ivs_result state =', json.state, ', result_id =', json.body && json.body.result_id);

  if (json.body && json.body.PlateResult) {
    const rec = mapPlateResult(json, 'test');
    console.log('[test] record ล่าสุดที่แปลงแล้ว:');
    console.log(JSON.stringify(rec, (k, v) => (k === 'raw' ? undefined : v), 2));
  } else {
    console.log('[test] ยังไม่มี PlateResult (อาจยังไม่มีรถผ่านตั้งแต่กล้องบูต)');
  }
})().catch((e) => {
  console.error('[test] ✗ ล้มเหลว:', e.message);
  process.exitCode = 1;
});
