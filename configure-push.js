'use strict';
// ตั้งค่าให้กล้อง "push" record มาที่ collector ของเรา (中心服务器 / HTTP center server)
//
// โครงสร้าง config ถอดมาจาก business.js (set_http_cfg / HTTPSENDER_MSG_FOR_CONFIG_ALL):
//   centerserver = { hostname(Base64), port, enable_ssl, ssl_port, http_timeout }
//   cs_alarm_plate = { enable, uri(Base64), plate_rlt_level, big_img, small_img, retransmission }
//   => กล้องจะต่อไปที่ hostname:port แล้ว POST record ป้ายไปที่ path = uri
//
// ⚠️ firmware ตัวนี้ endpoint config อาจต่างจาก UI มาตรฐาน — สคริปต์นี้จึง "อ่านก่อน":
//   node configure-push.js            -> login + probe + แสดง config ปัจจุบัน (ไม่แก้อะไร)
//   node configure-push.js --apply    -> สั่งตั้งค่าจริง (หลังยืนยัน endpoint แล้ว)

const config = require('./config');
const { CameraClient } = require('./lib/camera');
const { Base64 } = require('./lib/tiandy_crypto');

const APPLY = process.argv.includes('--apply');
const cam = new CameraClient(config.camera);

// candidate endpoints/methods สำหรับอ่าน config (firmware ต่างรุ่นใช้ต่างกัน)
async function probeGetConfig() {
  const attempts = [
    ['POST /request.php  get_http_cfg', () =>
      cam.apiPost('/request.php', JSON.stringify({ type: 'get_http_cfg', module: 'HTTPSENDER_MSG_FOR_CONFIG_ALL', body: {} }))],
    ['GET  vb.htm?gethttpconfigall get_http_cfg', () =>
      cam.getHttpPush({ type: 'get_http_cfg', module: 'HTTPSENDER_MSG_FOR_CONFIG_ALL' })],
    ['GET  vb.htm?gethttpconfigall get_ftp_cfg', () =>
      cam.getHttpPush({ type: 'get_ftp_cfg' })],
    ['POST /systemjson.php get_http_cfg', () =>
      cam.apiPost('/systemjson.php', JSON.stringify({ type: 'get_http_cfg', module: 'HTTPSENDER_MSG_FOR_CONFIG_ALL', body: {} }))],
  ];
  for (const [label, fn] of attempts) {
    try {
      const res = await fn();
      const ok = res.status === 200 && res.body && !/No such file|something isn|^NG/i.test(res.body);
      console.log(`\n— ${label}: status=${res.status} ${ok ? '✓' : '✗'}`);
      console.log('   ', res.body.slice(0, 300).replace(/\n/g, ' '));
    } catch (e) {
      console.log(`\n— ${label}: error ${e.message}`);
    }
    await new Promise((r) => setTimeout(r, 600)); // เว้นจังหวะ กัน rate-limit
  }
}

function buildSetPayload() {
  const u = new URL(config.push.publicUrl || `http://0.0.0.0:${config.push.listenPort}${config.push.path}`);
  return {
    type: 'set_http_cfg',
    module: 'HTTPSENDER_MSG_FOR_CONFIG_ALL',
    body: {
      centerserver: {
        hostname: Base64.encode(u.hostname, true),
        port: Number(u.port || 80),
        enable_ssl: 0,
        ssl_port: 443,
        http_timeout: 10,
      },
      cs_alarm_plate: {
        enable: 1,
        uri: Base64.encode(u.pathname || config.push.path, true),
        plate_rlt_level: 1,
        big_img: 0, // metadata อย่างเดียว -> ไม่ส่งรูป
        small_img: 0,
        retransmission: 1, // ส่งซ้ำถ้าปลายทางล่ม (กันข้อมูลหาย)
      },
    },
  };
}

(async () => {
  console.log(`[configure-push] login ${config.camera.host} ...`);
  await cam.login();
  console.log('[configure-push] login สำเร็จ');

  console.log('\n=== อ่าน config ปัจจุบัน (probe endpoint) ===');
  await probeGetConfig();

  if (!APPLY) {
    console.log('\nℹ️  โหมดอ่านอย่างเดียว. payload ที่ "จะ" ตั้ง (public URL = ' + (config.push.publicUrl || '(ยังไม่ตั้งใน .env)') + '):');
    console.log(JSON.stringify(buildSetPayload(), null, 2));
    console.log('\nรัน `node configure-push.js --apply` เพื่อตั้งค่าจริง (หลังยืนยัน endpoint จาก probe ด้านบน)');
    return;
  }

  if (!config.push.publicUrl) {
    console.error('✗ ต้องตั้ง PUSH_PUBLIC_URL ใน .env ก่อน (URL ที่กล้องจะยิงเข้ามา)');
    process.exitCode = 1;
    return;
  }
  console.log('\n=== APPLY: ตั้งค่า push ===');
  const payload = buildSetPayload();
  const res = await cam.setHttpPush(payload);
  console.log('ผลลัพธ์:', res.status, res.body.slice(0, 300));
  console.log('\nจากนั้นรัน push-server.js แล้วรอ record. ทดสอบยิงได้ด้วย testhttpserver.');
})().catch((e) => {
  console.error('[configure-push] error:', e.message);
  process.exitCode = 1;
});
