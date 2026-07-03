"""
บริการนับคนเดินผ่านกล้อง (YOLO + ByteTrack + line-crossing)
- อ่าน RTSP -> ตรวจจับคน (YOLO) -> ติดตาม ID (ByteTrack)
- นับตอนคนข้ามเส้น 2 เส้น (เข้า/ออก) -> บันทึกลง PostgreSQL (people_events)
- อัปเดตจำนวนคนในพื้นที่ตอนนี้ (people_live) + ทำภาพ live (counter/live.jpg)

รัน:  D:/yoloe/venv/Scripts/python.exe counter/count_people.py
ปรับตำแหน่งเส้น/กล้อง/โมเดล ได้ที่ counter/config.json
"""
import os, json, time, sys, datetime
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|stimeout;5000000"
import cv2
import pg8000.dbapi
from ultralytics import YOLO

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
DEV = CFG["device_name"]
LIVE_JPG = os.path.join(HERE, "live.jpg")


def log(*a):
    print("[count]", *a); sys.stdout.flush()


# ---------- ฐานข้อมูล ----------
class DB:
    def __init__(self, p):
        self.p = p; self.conn = None
    def connect(self):
        self.conn = pg8000.dbapi.connect(**self.p); self.conn.autocommit = True
    def _cur(self):
        if self.conn is None:
            self.connect()
        return self.conn.cursor()
    def event(self, line, direction, tid):
        ts = datetime.datetime.now()  # เวลาท้องถิ่น (ให้ตรงกับฝั่ง ANPR)
        for attempt in (1, 2):
            try:
                self._cur().execute(
                    "INSERT INTO people_events(device,line,direction,track_id,ts) VALUES(%s,%s,%s,%s,%s)",
                    (DEV, line, direction, int(tid), ts))
                return
            except Exception as e:
                log("db event error:", e); self.conn = None
    def live(self, occ):
        ts = datetime.datetime.now()
        for attempt in (1, 2):
            try:
                self._cur().execute(
                    "INSERT INTO people_live(device,occupancy,updated_at) VALUES(%s,%s,%s) "
                    "ON CONFLICT (device) DO UPDATE SET occupancy=EXCLUDED.occupancy, updated_at=EXCLUDED.updated_at",
                    (DEV, int(occ), ts))
                return
            except Exception as e:
                log("db live error:", e); self.conn = None


db = DB(CFG["db"])


# ---------- เรขาคณิตเส้น ----------
def side_of(p1, p2, pt):
    """เครื่องหมายของจุด pt เทียบเส้น p1->p2 (>0 ด้านหนึ่ง, <0 อีกด้าน)"""
    return (p2[0]-p1[0])*(pt[1]-p1[1]) - (p2[1]-p1[1])*(pt[0]-p1[0])


def main():
    log("โหลดโมเดล", CFG["model"])
    model = YOLO(CFG["model"])
    lines = CFG["lines"]
    counts = {ln["name"]: {"in": 0, "out": 0} for ln in lines}
    prev_side = {ln["name"]: {} for ln in lines}   # track_id -> เครื่องหมายก่อนหน้า
    last_live = 0.0
    W = H = None

    def open_stream():
        c = cv2.VideoCapture(CFG["rtsp_url"], cv2.CAP_FFMPEG)
        try: c.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception: pass
        return c

    cap = open_stream()
    log("เริ่มนับ... (Ctrl+C เพื่อหยุด)")
    fails = 0
    while True:
        ok, frame = cap.read()
        if not ok or frame is None:
            fails += 1
            if fails > 20:
                log("สตรีมหลุด — เชื่อมต่อใหม่"); cap.release(); time.sleep(2); cap = open_stream(); fails = 0
            continue
        fails = 0
        if W is None:
            H, W = frame.shape[:2]
            px_lines = [(ln, (int(ln["p1"][0]*W), int(ln["p1"][1]*H)),
                             (int(ln["p2"][0]*W), int(ln["p2"][1]*H))) for ln in lines]
            log(f"สตรีม {W}x{H}")

        res = model.track(frame, persist=True, classes=[0], conf=CFG["conf"],
                          imgsz=CFG["imgsz"], tracker="bytetrack.yaml", verbose=False)[0]
        boxes = res.boxes
        occupancy = 0
        current_ids = set()
        dets = []
        if boxes is not None and boxes.id is not None:
            xyxy = boxes.xyxy.cpu().numpy()
            ids = boxes.id.cpu().numpy().astype(int)
            occupancy = len(ids)
            for (x1, y1, x2, y2), tid in zip(xyxy, ids):
                current_ids.add(int(tid))
                feet = (int((x1+x2)/2), int(y2))   # จุดเท้า (กลาง-ล่างของกล่อง)
                dets.append((int(x1), int(y1), int(x2), int(y2), int(tid), feet))
                for ln, p1, p2 in px_lines:
                    s = side_of(p1, p2, feet)
                    cur_sign = 1 if s > 0 else (-1 if s < 0 else 0)
                    prev = prev_side[ln["name"]].get(tid)
                    if prev is not None and cur_sign != 0 and prev != 0 and cur_sign != prev:
                        direction = "in" if cur_sign == ln["in_side"] else "out"
                        counts[ln["name"]][direction] += 1
                        db.event(ln["name"], direction, tid)
                        log(f"ข้ามเส้น {ln['name']}: {direction} (id={tid}) "
                            f"[{ln['name']} in={counts[ln['name']]['in']} out={counts[ln['name']]['out']}]")
                    if cur_sign != 0:
                        prev_side[ln["name"]][tid] = cur_sign
            # เก็บกวาด id ที่หายไป
            for nm in prev_side:
                for tid in list(prev_side[nm]):
                    if tid not in current_ids:
                        prev_side[nm].pop(tid, None)

        # อัปเดต occupancy + ภาพ live ทุก N วินาที
        now = time.time()
        if now - last_live >= CFG["snapshot_every_sec"]:
            last_live = now
            db.live(occupancy)
            annotate_and_save(frame, px_lines, dets, counts, occupancy)

    # ไม่ถึง (loop ไม่จบ)


def annotate_and_save(frame, px_lines, dets, counts, occupancy):
    img = frame.copy()
    COLORS = [(0, 200, 0), (0, 140, 255)]
    for i, (ln, p1, p2) in enumerate(px_lines):
        c = COLORS[i % len(COLORS)]
        cv2.line(img, p1, p2, c, 3)
        txt = f"{ln['name']}  IN {counts[ln['name']]['in']} / OUT {counts[ln['name']]['out']}"
        cv2.putText(img, txt, (min(p1[0], p2[0]), min(p1[1], p2[1]) - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, 2)
    for (x1, y1, x2, y2, tid, feet) in dets:
        cv2.rectangle(img, (x1, y1), (x2, y2), (255, 80, 0), 2)
        cv2.circle(img, feet, 4, (0, 0, 255), -1)
        cv2.putText(img, f"#{tid}", (x1, y1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 80, 0), 2)
    cv2.rectangle(img, (0, 0), (260, 34), (20, 20, 20), -1)
    cv2.putText(img, f"in area now: {occupancy}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    tmp = os.path.join(HERE, "live_tmp.jpg")  # ต้องลงท้าย .jpg ให้ cv2 รู้ format
    if cv2.imwrite(tmp, img, [cv2.IMWRITE_JPEG_QUALITY, 75]):
        # Windows: ไฟล์อาจถูกล็อกชั่วขณะตอน Flask อ่านไปเสิร์ฟ -> retry ไม่ให้ crash
        for _ in range(6):
            try:
                os.replace(tmp, LIVE_JPG)
                return
            except PermissionError:
                time.sleep(0.05)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("หยุด")
