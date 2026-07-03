'use strict';
require('dotenv').config();

const config = {
  pg: {
    host: process.env.PGHOST || 'localhost',
    port: parseInt(process.env.PGPORT || '5432', 10),
    database: process.env.PGDATABASE || 'cctv',
    user: process.env.PGUSER || 'postgres',
    password: process.env.PGPASSWORD || '',
  },
  camera: {
    host: process.env.CAMERA_HOST || '202.137.144.231',
    port: parseInt(process.env.CAMERA_PORT || '80', 10),
    user: process.env.CAMERA_USER || 'admin',
    pass: process.env.CAMERA_PASS || 'admin',
    // AES key used by the Tiandy web login (reverse-engineered from js/login.js)
    aesKey: '天天',
  },
  poll: {
    intervalMs: parseInt(process.env.POLL_INTERVAL_MS || '800', 10),
  },
  push: {
    listenHost: process.env.PUSH_LISTEN_HOST || '0.0.0.0',
    listenPort: parseInt(process.env.PUSH_LISTEN_PORT || '9088', 10),
    path: process.env.PUSH_PATH || '/anpr',
    publicUrl: process.env.PUSH_PUBLIC_URL || '',
  },
  dumpRaw: process.env.DUMP_RAW === '1',
};

module.exports = config;
