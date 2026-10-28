import sys, time, statistics as st, cv2
from ultralytics import YOLO
cap = cv2.VideoCapture(sys.argv[1])
n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
frames = []
for i in range(40):
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(i * n / 40))
    ok, f = cap.read()
    if ok:
        frames.append(cv2.resize(f, (1280, 720)))
cap.release()
if not frames:
    sys.exit("Could not read the video")
m = YOLO("models/yolov8n.pt")
m.predict(frames[0], imgsz=640, verbose=False)
print("frames tested:", len(frames))
for s in (640, 480, 416, 320):
    ms, people = [], []
    for f in frames:
        t = time.perf_counter()
        r = m.predict(f, classes=[0], conf=0.25, iou=0.5, imgsz=s, device="cpu", verbose=False)[0]
        ms.append((time.perf_counter() - t) * 1000)
        people.append(int((r.boxes.conf >= 0.45).sum()))
    print(s, "median", round(st.median(ms)), "ms | fastest", round(min(ms)), "ms | people found per frame", round(sum(people) / len(people), 2))
