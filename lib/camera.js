'use strict';
// Tiandy (天地伟业) ANPR camera HTTP client.
// Reverse-engineered from the device web UI (js/login.js, js/common.js, js/business.js).
//   Login  : POST /login.php  body = AesCtr.encrypt("user:pass", key="天天", 128)
//            headers: current_time=<unix秒>, response_type=json  -> Set-Cookie: sessionID=...
//   Records: GET /ivs_result.php  {"result_id":N}  -> latest PlateResult JSON
// The device rate-limits bursts, so requests are serialized with backoff + auto-relogin.

const http = require('http');
const { AesCtr } = require('./tiandy_crypto.js');

class CameraClient {
  constructor(cfg) {
    this.host = cfg.host;
    this.port = cfg.port;
    this.user = cfg.user;
    this.pass = cfg.pass;
    this.aesKey = cfg.aesKey || '天天';
    this.cookie = null;
  }

  _request(path, method, body) {
    return new Promise((resolve, reject) => {
      const data = body || '';
      const headers = {
        'Content-Type': 'text/plain',
        'Content-Length': Buffer.byteLength(data),
        current_time: Math.floor(Date.now() / 1000),
        response_type: 'json',
      };
      if (this.cookie) headers['Cookie'] = this.cookie;
      const req = http.request(
        { host: this.host, port: this.port, path, method, headers, timeout: 15000 },
        (resp) => {
          const chunks = [];
          resp.on('data', (d) => chunks.push(d));
          resp.on('end', () =>
            resolve({
              status: resp.statusCode,
              headers: resp.headers,
              body: Buffer.concat(chunks).toString('utf8'),
            })
          );
        }
      );
      req.on('error', reject);
      req.on('timeout', () => req.destroy(new Error('request timeout')));
      if (data) req.write(data);
      req.end();
    });
  }

  async login() {
    const outtext = AesCtr.encrypt(`${this.user}:${this.pass}`, this.aesKey, 128);
    const res = await this._request('/login.php', 'POST', outtext);
    const sc = res.headers['set-cookie'];
    if (res.status === 200 && sc && sc.length) {
      this.cookie = sc[0].split(';')[0]; // sessionID=...
      return true;
    }
    throw new Error(`login failed: status=${res.status} body=${res.body.slice(0, 120)}`);
  }

  // A logged-out / expired session returns an HTML "TimeOut PleaseRelogging" page.
  _isSessionExpired(res) {
    return /TimeOut|PleaseRelogging|login\.htm|state.*401/i.test(res.body) && res.body[0] !== '{';
  }

  // GET with automatic (re)login on missing/expired session.
  async apiGet(path, body, retries = 1) {
    if (!this.cookie) await this.login();
    let res = await this._request(path, 'GET', body);
    if (this._isSessionExpired(res) && retries > 0) {
      this.cookie = null;
      await this.login();
      res = await this._request(path, 'GET', body);
    }
    return res;
  }

  async apiPost(path, body, retries = 1) {
    if (!this.cookie) await this.login();
    let res = await this._request(path, 'POST', body);
    if (this._isSessionExpired(res) && retries > 0) {
      this.cookie = null;
      await this.login();
      res = await this._request(path, 'POST', body);
    }
    return res;
  }

  // Fetch a binary resource (e.g. JPEG snapshot) with the session cookie, with relogin retry.
  getBinary(path) {
    return new Promise((resolve, reject) => {
      const doReq = () => {
        const headers = { current_time: Math.floor(Date.now() / 1000) };
        if (this.cookie) headers['Cookie'] = this.cookie;
        const req = http.request(
          { host: this.host, port: this.port, path, method: 'GET', headers, timeout: 15000 },
          (resp) => {
            const chunks = [];
            resp.on('data', (d) => chunks.push(d));
            resp.on('end', () =>
              resolve({ status: resp.statusCode, ctype: resp.headers['content-type'], buf: Buffer.concat(chunks) })
            );
          }
        );
        req.on('error', reject);
        req.on('timeout', () => req.destroy(new Error('snapshot timeout')));
        req.end();
      };
      if (!this.cookie) this.login().then(doReq).catch(reject);
      else doReq();
    });
  }

  // Fetch the full-frame snapshot of the latest recognition result (JPEG bytes) or null.
  async getSnapshot() {
    const res = await this.getBinary('/snapshot/last_ivs_result.jpg?t=' + Date.now());
    if (res.status === 200 && res.buf.length > 100 && res.buf[0] === 0xff && res.buf[1] === 0xd8) {
      return res.buf; // valid JPEG
    }
    return null;
  }

  // Fetch the latest recognition result. Pass the last-seen result_id to detect new captures.
  async getLatestResult(lastId = 0) {
    const res = await this.apiGet('/ivs_result.php', JSON.stringify({ result_id: lastId }));
    try {
      return JSON.parse(res.body);
    } catch (e) {
      throw new Error(`ivs_result parse error: ${res.body.slice(0, 120)}`);
    }
  }

  // Configure the camera's HTTP active-push (智能交通 HTTP 上传).
  async setHttpPush(jsonReq) {
    return this.apiGet('/vb.htm?sethttpconfigall=' + encodeURIComponent(JSON.stringify(jsonReq)));
  }
  async getHttpPush(jsonReq) {
    return this.apiGet('/vb.htm?gethttpconfigall=' + encodeURIComponent(JSON.stringify(jsonReq)));
  }
  async testHttpServer(jsonReq) {
    return this.apiGet('/vb.htm?testhttpserver=' + encodeURIComponent(JSON.stringify(jsonReq)));
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

module.exports = { CameraClient, sleep };
