"""
Web app แสดงข้อมูลป้ายทะเบียนจากกล้อง ANPR (ตาราง plate_records ใน PostgreSQL)
Flask + pg8000 (pure-Python) — self-contained, ไม่พึ่ง CDN

รัน:
    cd D:\\cctv-log\\webapp
    venv\\Scripts\\python -m pip install -r requirements.txt   (ครั้งแรก)
    venv\\Scripts\\python app.py
เปิด http://localhost:8090
"""
import os
import re
import json
import time
import hashlib
from datetime import datetime, date
from urllib.parse import urlparse, unquote

from flask import (Flask, jsonify, request, render_template, Response,
                   stream_with_context, send_from_directory, send_file, abort)
import pg8000.dbapi
from PIL import Image

# โฟลเดอร์รูปที่ collector เซฟไว้ (D:\cctv-log\images) + แคช thumbnail
IMAGES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'images'))
CACHE_DIR = os.path.join(IMAGES_DIR, '.cache')
os.makedirs(CACHE_DIR, exist_ok=True)

# โฟลเดอร์ counter (นับคน) — ภาพ live + label เส้นจาก config
COUNTER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'counter'))


def line_labels():
    try:
        cfg = json.load(open(os.path.join(COUNTER_DIR, 'config.json'), encoding='utf-8'))
        return {ln['name']: ln.get('label', ln['name']) for ln in cfg.get('lines', [])}
    except Exception:
        return {}

# ── โหลด .env (ของโปรเจกต์แม่ D:\cctv-log) ─────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))
    load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))
except Exception:
    pass


def db_params():
    """อ่านการเชื่อมต่อจาก DATABASE_URL หรือ PG* (fallback = aidc_logs)."""
    url = os.environ.get('DATABASE_URL')
    if url:
        p = urlparse(url)
        return dict(
            host=p.hostname or 'localhost',
            port=p.port or 5432,
            user=unquote(p.username) if p.username else 'postgres',
            password=unquote(p.password) if p.password else '',
            database=(p.path or '/aidc_logs').lstrip('/') or 'aidc_logs',
        )
    return dict(
        host=os.environ.get('PGHOST', 'localhost'),
        port=int(os.environ.get('PGPORT', '5432')),
        user=os.environ.get('PGUSER', 'postgres'),
        password=os.environ.get('PGPASSWORD', ''),
        database=os.environ.get('PGDATABASE', 'aidc_logs'),
    )


def get_conn():
    conn = pg8000.dbapi.connect(**db_params())
    return conn


# ── mapping รหัส -> ข้อความ (ພາສາລາວ, best-effort ตาม Tiandy) ─────────
PLATE_COLOR = {0: 'ບໍ່ຮູ້', 1: 'ຟ້າ', 2: 'ເຫຼືອງ', 3: 'ຂາວ', 4: 'ດຳ',
               5: 'ຂຽວ', 6: 'ເຫຼືອງ-ຂຽວ', 9: 'ແດງ', 255: 'ບໍ່ຮູ້'}
CAR_COLOR = {0: 'ບໍ່ຮູ້', 1: 'ຂາວ', 2: 'ເງິນ', 3: 'ເທົາ', 4: 'ດຳ', 5: 'ແດງ',
             6: 'ຟ້າ', 7: 'ເຫຼືອງ', 8: 'ຂຽວ', 9: 'ນ້ຳຕານ', 255: 'ບໍ່ຮູ້'}
# trigger (uBitsTrigType) — ອ້າງອີງຈາກ business.js ຂອງກ້ອງ
TRIGGER = {1: 'ຈື່ຈຳສະຖຽນ', 2: 'ກະຕຸ້ນ', 4: 'ຖ່າຍພາບເອງ', 8: 'ຂົດລວດເສມືອນ',
           64: 'ລົດຈອດ', 65: 'ລົດຈອດ (ຄືນ)', 66: 'ລົດຖອຍຫຼັງ', 68: 'ຕິດຕາມ'}

PLATE_COLOR_HEX = {'ຟ້າ': '#2563eb', 'ເຫຼືອງ': '#eab308', 'ຂາວ': '#e5e7eb',
                   'ດຳ': '#111827', 'ຂຽວ': '#16a34a', 'ແດງ': '#dc2626',
                   'ເຫຼືອງ-ຂຽວ': '#84cc16', 'ບໍ່ຮູ້': '#9ca3af'}

app = Flask(__name__)


def row_to_dict(cols, row):
    d = dict(zip(cols, row))
    # แปลงเวลาเป็น string
    for k in ('trigger_time', 'created_at'):
        if isinstance(d.get(k), datetime):
            d[k] = d[k].strftime('%Y-%m-%d %H:%M:%S')
    pc = PLATE_COLOR.get(d.get('plate_color'), None)
    cc = CAR_COLOR.get(d.get('car_color'), None)
    d['plate_color_label'] = pc or (f"ລະຫັດ {d['plate_color']}" if d.get('plate_color') is not None else '-')
    d['plate_color_hex'] = PLATE_COLOR_HEX.get(pc, '#9ca3af')
    d['car_color_label'] = cc or (f"ລະຫັດ {d['car_color']}" if d.get('car_color') is not None else '-')
    d['event_label'] = TRIGGER.get(d.get('trigger_type'), (f"ເຫດການ {d['event_type']}" if d.get('event_type') is not None else '-'))

    # URL รูปภาพ (ภาพเต็ม / thumbnail / ครอปป้าย)
    img = d.get('image_file')
    if img:
        d['image_url'] = '/images/' + img
        d['thumb_url'] = '/thumb/' + img
        bb = d.get('plate_bbox')
        if isinstance(bb, str):
            try:
                bb = json.loads(bb)
            except Exception:
                bb = None
        if (isinstance(bb, dict)
                and all(isinstance(bb.get(k), (int, float)) for k in ('left', 'top', 'right', 'bottom'))
                and bb['right'] > bb['left'] and bb['bottom'] > bb['top']):
            d['plate_url'] = f"/plate/{img}?l={bb['left']}&t={bb['top']}&r={bb['right']}&b={bb['bottom']}"
        else:
            d['plate_url'] = '/thumb/' + img  # ไม่พบป้าย -> ใช้ภาพย่อแทน
    else:
        d['image_url'] = d['thumb_url'] = d['plate_url'] = None
    d.pop('plate_bbox', None)
    return d


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/records')
def api_records():
    plate = (request.args.get('plate') or '').strip()
    start = (request.args.get('start') or '').strip()
    end = (request.args.get('end') or '').strip()
    try:
        limit = min(max(int(request.args.get('limit', 50)), 1), 500)
    except ValueError:
        limit = 50
    try:
        offset = max(int(request.args.get('offset', 0)), 0)
    except ValueError:
        offset = 0

    where, params = [], []
    if plate:
        where.append('license ILIKE %s')
        params.append(f'%{plate}%')
    if start:
        where.append('trigger_time >= %s')
        params.append(start)
    if end:
        where.append('trigger_time <= %s')
        params.append(end)
    wsql = ('WHERE ' + ' AND '.join(where)) if where else ''

    cols = RECORD_COLS
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(f'SELECT COUNT(*) FROM plate_records {wsql}', params)
        total = cur.fetchone()[0]
        cur.execute(
            f"SELECT {', '.join(cols)} FROM plate_records {wsql} "
            f"ORDER BY trigger_time DESC NULLS LAST, id DESC LIMIT %s OFFSET %s",
            params + [limit, offset],
        )
        rows = [row_to_dict(cols, r) for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify({'total': total, 'limit': limit, 'offset': offset, 'rows': rows})


RECORD_COLS = ['id', 'device_sn', 'result_id', 'license', 'plate_color', 'car_color',
               'event_type', 'trigger_type', 'trigger_time', 'lane', 'plate_bbox',
               'image_file', 'source', 'created_at']


@app.route('/api/stream')
def api_stream():
    """ส่ง record ใหม่แบบ realtime ผ่าน SSE (Server-Sent Events).
    เบราว์เซอร์เปิด EventSource('/api/stream') แล้วรับ event 'plate' ทันทีที่มีรถผ่าน."""
    def gen():
        conn = get_conn()
        try:
            conn.autocommit = True  # ให้เห็นแถวที่ commit ใหม่ทุกครั้ง
        except Exception:
            pass
        cur = conn.cursor()
        cur.execute('SELECT COALESCE(MAX(id), 0) FROM plate_records')
        last = cur.fetchone()[0]
        yield 'retry: 3000\n: connected\n\n'
        beat = 0
        try:
            while True:
                cur.execute(
                    f"SELECT {', '.join(RECORD_COLS)} FROM plate_records "
                    f"WHERE id > %s ORDER BY id ASC LIMIT 100", (last,))
                for r in cur.fetchall():
                    d = row_to_dict(RECORD_COLS, r)
                    last = d['id']
                    yield f"event: plate\ndata: {json.dumps(d, ensure_ascii=False)}\n\n"
                beat += 1
                if beat % 15 == 0:
                    yield ': ping\n\n'   # heartbeat กัน connection หลุด
                time.sleep(1)
        except GeneratorExit:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    return Response(stream_with_context(gen()), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no',
                             'Connection': 'keep-alive'})


def _safe_image(fn):
    full = os.path.abspath(os.path.join(IMAGES_DIR, fn))
    if not full.startswith(IMAGES_DIR + os.sep) or not os.path.isfile(full):
        abort(404)
    return full


@app.route('/images/<path:fn>')
def serve_image(fn):
    _safe_image(fn)
    return send_from_directory(IMAGES_DIR, fn, max_age=86400)


@app.route('/thumb/<path:fn>')
def serve_thumb(fn):
    src = _safe_image(fn)
    out = os.path.join(CACHE_DIR, hashlib.md5(('t320:' + fn).encode()).hexdigest() + '.jpg')
    if not os.path.isfile(out):
        try:
            im = Image.open(src).convert('RGB')
            im.thumbnail((320, 320))
            im.save(out, 'JPEG', quality=80)
        except Exception:
            abort(404)
    return send_file(out, max_age=86400)


@app.route('/plate/<path:fn>')
def serve_plate(fn):
    src = _safe_image(fn)
    try:
        l, t, r, b = (int(request.args[k]) for k in ('l', 't', 'r', 'b'))
    except Exception:
        return serve_thumb(fn)
    if r <= l or b <= t:  # กล่องป้ายไม่ถูกต้อง -> ใช้ภาพย่อ
        return serve_thumb(fn)
    out = os.path.join(CACHE_DIR, hashlib.md5(f'p:{fn}:{l},{t},{r},{b}'.encode()).hexdigest() + '.jpg')
    if not os.path.isfile(out):
        try:
            im = Image.open(src).convert('RGB')
            W, H = im.size
            pw, ph = int((r - l) * 0.15), int((b - t) * 0.45)  # เผื่อขอบรอบป้าย
            crop = im.crop((max(0, l - pw), max(0, t - ph), min(W, r + pw), min(H, b + ph)))
            if 0 < crop.width < 380:  # ขยายให้อ่านง่าย
                crop = crop.resize((380, max(1, round(crop.height * 380 / crop.width))))
            crop.save(out, 'JPEG', quality=85)
        except Exception:
            abort(404)
    return send_file(out, max_age=86400)


@app.route('/people/live.jpg')
def people_live_img():
    p = os.path.join(COUNTER_DIR, 'live.jpg')
    if not os.path.isfile(p):
        abort(404)
    resp = send_file(p, max_age=0)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/api/people')
def api_people():
    labels = line_labels()
    conn = get_conn()
    try:
        cur = conn.cursor()
        # จำนวนคนในพื้นที่ตอนนี้ (ล่าสุด)
        cur.execute("SELECT occupancy, to_char(updated_at,'YYYY-MM-DD HH24:MI:SS') "
                    "FROM people_live ORDER BY updated_at DESC LIMIT 1")
        row = cur.fetchone()
        occupancy = row[0] if row else 0
        occ_updated = row[1] if row else None

        # เข้า/ออก วันนี้ แยกตามเส้น
        cur.execute("SELECT line, direction, COUNT(*) FROM people_events "
                    "WHERE ts::date = CURRENT_DATE GROUP BY line, direction")
        agg = {}
        for ln, d, c in cur.fetchall():
            agg.setdefault(ln, {'in': 0, 'out': 0})[d] = int(c)
        # เรียงตาม config ก่อน แล้วเติมเส้นอื่นที่มีใน DB
        order = list(labels.keys())
        for ln in agg:
            if ln not in order:
                order.append(ln)
        lines = [{'name': ln, 'label': labels.get(ln, ln),
                  'in': agg.get(ln, {}).get('in', 0), 'out': agg.get(ln, {}).get('out', 0)}
                 for ln in order]
        today_in = sum(l['in'] for l in lines)
        today_out = sum(l['out'] for l in lines)

        # เข้า/ออก ต่อชั่วโมง (วันนี้)
        cur.execute("SELECT EXTRACT(HOUR FROM ts)::int, direction, COUNT(*) FROM people_events "
                    "WHERE ts::date = CURRENT_DATE GROUP BY 1, 2")
        hin, hout = {}, {}
        for h, d, c in cur.fetchall():
            (hin if d == 'in' else hout)[int(h)] = int(c)
        by_hour = [{'hour': h, 'in': hin.get(h, 0), 'out': hout.get(h, 0)} for h in range(24)]

        cur.execute("SELECT COUNT(*) FROM people_events")
        total_all = cur.fetchone()[0]
    finally:
        conn.close()

    return jsonify({'occupancy': occupancy, 'occupancy_updated': occ_updated,
                    'lines': lines, 'today_in': today_in, 'today_out': today_out,
                    'by_hour': by_hour, 'total_all': total_all})


@app.route('/api/people/events')
def api_people_events():
    """log การเดินผ่าน (แต่ละครั้ง) พร้อมวัน–เวลา สำหรับแสดงเป็นตาราง"""
    labels = line_labels()
    try:
        limit = min(max(int(request.args.get('limit', 50)), 1), 500)
    except ValueError:
        limit = 50
    line = (request.args.get('line') or '').strip()
    where, params = [], []
    if line:
        where.append('line = %s')
        params.append(line)
    wsql = ('WHERE ' + ' AND '.join(where)) if where else ''
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT to_char(ts,'YYYY-MM-DD'), to_char(ts,'HH24:MI:SS'), line, direction, track_id "
                    f"FROM people_events {wsql} ORDER BY id DESC LIMIT %s", params + [limit])
        rows = [{'date': r[0], 'time': r[1], 'line': r[2],
                 'label': labels.get(r[2], r[2]), 'direction': r[3], 'track_id': r[4]}
                for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify({'rows': rows})


@app.route('/api/summary')
def api_summary():
    """ข้อมูลสรุปสำหรับหน้า Dashboard: ยอดรวม, ต่อชั่วโมง, 7 วัน, top ป้าย, สัดส่วนสี, ล่าสุด"""
    conn = get_conn()
    try:
        cur = conn.cursor()

        def scalar(q):
            cur.execute(q)
            return cur.fetchone()[0]

        total = scalar('SELECT COUNT(*) FROM plate_records')
        today = scalar("SELECT COUNT(*) FROM plate_records WHERE trigger_time::date = CURRENT_DATE")
        this_hour = scalar("SELECT COUNT(*) FROM plate_records "
                           "WHERE date_trunc('hour', trigger_time) = date_trunc('hour', now())")
        plates = scalar("SELECT COUNT(DISTINCT license) FROM plate_records "
                        "WHERE license IS NOT NULL AND license <> '' AND license <> '_NONE_'")
        last = scalar("SELECT to_char(MAX(trigger_time),'YYYY-MM-DD HH24:MI:SS') FROM plate_records")

        # จำนวนต่อชั่วโมง (วันนี้) 0..23
        cur.execute("SELECT EXTRACT(HOUR FROM trigger_time)::int, COUNT(*) "
                    "FROM plate_records WHERE trigger_time::date = CURRENT_DATE GROUP BY 1")
        hmap = {int(r[0]): int(r[1]) for r in cur.fetchall()}
        by_hour = [{'hour': h, 'count': hmap.get(h, 0)} for h in range(24)]

        # จำนวนต่อวัน (7 วันล่าสุด) — เติมวันที่ครบด้วย generate_series
        cur.execute("""
            SELECT to_char(d, 'YYYY-MM-DD'), COALESCE(x.c, 0)
            FROM generate_series(CURRENT_DATE - INTERVAL '6 days', CURRENT_DATE, INTERVAL '1 day') d
            LEFT JOIN (SELECT trigger_time::date dd, COUNT(*) c FROM plate_records GROUP BY 1) x
                   ON x.dd = d::date
            ORDER BY d
        """)
        by_day = [{'date': r[0], 'count': int(r[1])} for r in cur.fetchall()]

        # ป้ายที่พบบ่อยสุด
        cur.execute("SELECT license, COUNT(*) FROM plate_records "
                    "WHERE license IS NOT NULL AND license <> '' AND license <> '_NONE_' "
                    "GROUP BY license ORDER BY 2 DESC, license LIMIT 8")
        top_plates = [{'license': r[0], 'count': int(r[1])} for r in cur.fetchall()]

        # สัดส่วนสีป้าย
        cur.execute("SELECT plate_color, COUNT(*) FROM plate_records GROUP BY plate_color ORDER BY 2 DESC")
        by_color = []
        for r in cur.fetchall():
            lbl = PLATE_COLOR.get(r[0], (f'ລະຫັດ {r[0]}' if r[0] is not None else 'ບໍ່ຮູ້'))
            by_color.append({'label': lbl, 'hex': PLATE_COLOR_HEX.get(lbl, '#9ca3af'), 'count': int(r[1])})

        # ล่าสุด 8 รายการ
        cur.execute(f"SELECT {', '.join(RECORD_COLS)} FROM plate_records ORDER BY id DESC LIMIT 8")
        recent = [row_to_dict(RECORD_COLS, r) for r in cur.fetchall()]
    finally:
        conn.close()

    return jsonify({'total': total, 'today': today, 'this_hour': this_hour,
                    'distinct_plates': plates, 'last': last, 'by_hour': by_hour,
                    'by_day': by_day, 'top_plates': top_plates, 'by_color': by_color,
                    'recent': recent})


@app.route('/api/stats')
def api_stats():
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute('SELECT COUNT(*) FROM plate_records')
        total = cur.fetchone()[0]
        cur.execute('SELECT COUNT(*) FROM plate_records WHERE trigger_time::date = CURRENT_DATE')
        today = cur.fetchone()[0]
        cur.execute('SELECT COUNT(DISTINCT license) FROM plate_records WHERE license IS NOT NULL')
        plates = cur.fetchone()[0]
        cur.execute("SELECT to_char(MAX(trigger_time),'YYYY-MM-DD HH24:MI:SS') FROM plate_records")
        last = cur.fetchone()[0]
    finally:
        conn.close()
    return jsonify({'total': total, 'today': today, 'distinct_plates': plates, 'last': last})


if __name__ == '__main__':
    port = int(os.environ.get('WEB_PORT', '8090'))
    app.run(host='0.0.0.0', port=port, debug=True, threaded=True)
