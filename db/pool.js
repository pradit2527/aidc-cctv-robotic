'use strict';
const { Pool } = require('pg');
const config = require('../config');

// client_encoding UTF8 is required so Lao/Unicode plates store correctly.
const pool = new Pool({ ...config.pg, client_encoding: 'UTF8' });

pool.on('error', (err) => {
  console.error('[pg] idle client error:', err.message);
});

module.exports = pool;
