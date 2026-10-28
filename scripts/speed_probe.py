import os, time, numpy as np, torch
from ultralytics import YOLO
print("torch threads:", torch.get_num_threads(), "| cpu cores:", os.cpu_count())
m = YOLO("models/yolov8n.pt")
img = np.zeros((720, 1280, 3), np.uint8)
for s in (640, 480, 320):
    m.predict(img, imgsz=s, verbose=False)
    t = time.perf_counter()
    for _ in range(10):
        m.predict(img, imgsz=s, verbose=False)
    print(s, round((time.perf_counter() - t) * 100), "ms per detection")
