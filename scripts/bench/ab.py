import sys, time, os, json, cv2
sys.path.insert(0, "/app/app")
from config import MODEL_PATHS
from keypoint_pipeline import KeypointPipeline
import torch
p = KeypointPipeline(keypoint_model_path=MODEL_PATHS["keypoint"], player_model_path=MODEL_PATHS["player"],
                     seg_model_path=MODEL_PATHS["seg"], ball_model_path=MODEL_PATHS["ball"])
cap = cv2.VideoCapture(sys.argv[1])
for i in range(3): ok, f = cap.read(); p._analyze_frame_for_sequence(f, i)
N = 40; c0 = os.times(); t0 = time.perf_counter()
for i in range(N): ok, f = cap.read(); p._analyze_frame_for_sequence(f, i + 3)
dt = time.perf_counter() - t0; c1 = os.times()
thr = open("/sys/fs/cgroup/cpu.stat").read().split()
st = dict(zip(thr[::2], thr[1::2]))
print(json.dumps({"threads": torch.get_num_threads(), "s_per_frame": round(dt / N, 3),
                  "cpu_s_per_frame": round((c1.user - c0.user + c1.system - c0.system) / N, 3),
                  "throttled_s": round(int(st.get("throttled_usec", 0)) / 1e6, 1)}))
