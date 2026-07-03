"""ดึงเฟรมจากกล้อง วาดเส้นนับตาม config.json แล้วเซฟเป็นรูป — ไว้เช็ค/ปรับตำแหน่งเส้น
รัน:  python counter/preview_lines.py  ->  counter/preview.jpg
"""
import os, json, cv2
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|stimeout;5000000"

HERE = os.path.dirname(__file__)
cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))

cap = cv2.VideoCapture(cfg["rtsp_url"], cv2.CAP_FFMPEG)
frame = None
for _ in range(6):
    ok, f = cap.read()
    if ok:
        frame = f
cap.release()
if frame is None:
    raise SystemExit("อ่านเฟรมไม่ได้")

H, W = frame.shape[:2]
COLORS = [(0, 200, 0), (0, 140, 255)]  # BGR: เขียว, ส้ม
for i, ln in enumerate(cfg["lines"]):
    p1 = (int(ln["p1"][0] * W), int(ln["p1"][1] * H))
    p2 = (int(ln["p2"][0] * W), int(ln["p2"][1] * H))
    c = COLORS[i % len(COLORS)]
    cv2.line(frame, p1, p2, c, 3)
    cv2.circle(frame, p1, 6, c, -1)
    cv2.circle(frame, p2, 6, c, -1)
    cv2.putText(frame, ln["name"], (min(p1[0], p2[0]), min(p1[1], p2[1]) - 8),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, c, 2)

out = os.path.join(HERE, "preview.jpg")
cv2.imwrite(out, frame)
print(f"frame {W}x{H} -> {out}")
