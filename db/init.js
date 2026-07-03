'use strict';
// สร้าง table plate_records (รันครั้งเดียว):  node db/init.js
const fs = require('fs');
const path = require('path');
const pool = require('./pool');

(async () => {
  const sql = fs.readFileSync(path.join(__dirname, 'schema.sql'), 'utf8');
  try {
    await pool.query(sql);
    console.log('✓ สร้าง/ตรวจสอบตาราง plate_records เรียบร้อย');
  } catch (e) {
    console.error('✗ init DB ล้มเหลว:', e.message);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
})();
