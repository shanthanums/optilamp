"""OptiLamp monitor: three independent outputs every second
   1) STATE    : AWAKE / DROWSY   (eyes: PERCLOS + micro-sleep, regardless of activity)
   2) YAWN     : yes / no         (mouth, regardless of activity or state)
   3) ACTIVITY : READING / WRITING / USING PHONE / HEAD DOWN / NO ACTIVITY  (YOLO best.pt)
   Reading or writing while AWAKE is reported as CONCENTRATING.

Two cameras: the BOTTOM camera is the main one. If something (like a laptop
lid) blocks it, the TOP camera takes over by itself and keeps tracking, then
it switches back when the bottom camera can see you again.

Everything is sent to OptiLamp (python app.py) every second, with camera
pictures for the dashboard and evidence clips. status_log.csv is still written.

Setup:  pip install -r requirements-camera.txt
Run:    python camera/optilamp_monitor.py
          (camera addresses come from OptiLamp's Settings page)
        python camera/optilamp_monitor.py --source http://192.168.1.31:81/stream --top http://192.168.1.32:81/stream
        python camera/optilamp_monitor.py --source 0              (laptop webcam, for testing)
Keys:   c = calibrate eyes (sit in your normal posture, eyes open, 3 s)
        y = calibrate yawn (yawn widely for 3 s)      t = switch camera by hand      q = quit
        (Calibrate buttons on the website's Live view do the same.)
Log:    status_log.csv (one row per second)
"""
import argparse, csv, json, queue, threading, time, urllib.request
from collections import deque, Counter
from pathlib import Path
import cv2, numpy as np, mediapipe as mp

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--source", default="", help="bottom (main) camera: stream URL, video file or webcam number")
ap.add_argument("--top", default="", help="top (backup) camera: stream URL or webcam number")
ap.add_argument("--model", default=str(HERE / "best.pt"))
ap.add_argument("--phone-model", default=str(HERE / "yolo11n.pt"))   # pretrained COCO model, detects "cell phone"
ap.add_argument("--log", default="status_log.csv")
ap.add_argument("--server", default="http://localhost:8085", help="OptiLamp running on this laptop")
ap.add_argument("--no-server", action="store_true", help="only show the window and write the CSV")
ap.add_argument("--no-window", action="store_true")
args = ap.parse_args()

# ---------------- thresholds (tune on your own face) ----------------
EAR_T        = 0.21   # eye counted as closed below this (press c to calibrate)
PERCLOS_WIN  = 30.0   # seconds of history for PERCLOS
PERCLOS_T    = 0.25   # drowsy if eyes closed > 25 % of the last 30 s
MICROSLEEP_S = 1.5    # drowsy immediately if eyes stay closed this long
MAR_YAWN     = 0.50   # mouth wide open above this (press y to calibrate)
YAWN_SEC     = 0.4    # ... for this long = a yawn (lower = faster)
YAWN_HOLD    = 4.0    # keep showing YAWN this long after it is detected
YOLO_CONF    = 0.40
YOLO_EVERY   = 3      # run YOLO on every 3rd frame (saves CPU)
ACT_SMOOTH_S = 1.5    # activity = majority vote over this window
BLOCKED_S    = 3.0    # bottom camera sees no face this long -> try the top camera
BACK_S       = 2.0    # bottom camera sees a face again this long -> switch back
SEND_FPS     = 5      # pictures per second sent to the dashboard (active camera)

L_EYE = [362, 385, 387, 263, 373, 380]
R_EYE = [33, 160, 158, 133, 153, 144]
MOUTH_V = [(13, 14), (81, 178), (311, 402)]
MOUTH_H = (78, 308)
PRIORITY = ["phone_use", "writing", "reading", "bow_head"]   # specific activity beats head-down
LABEL = {"phone_use": "USING PHONE", "writing": "WRITING", "reading": "READING",
         "bow_head": "HEAD DOWN", None: "NO ACTIVITY"}

def dist(a, b): return float(np.linalg.norm(a - b))
def ear(p, i):
    p1, p2, p3, p4, p5, p6 = [p[k] for k in i]
    return (dist(p2, p6) + dist(p3, p5)) / (2.0 * dist(p1, p4))
def mar(p):
    v = sum(dist(p[a], p[b]) for a, b in MOUTH_V) / len(MOUTH_V)
    return v / dist(p[MOUTH_H[0]], p[MOUTH_H[1]])


# ---------------- talking to OptiLamp ----------------
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # OptiLamp is on this laptop: no proxy

def server_get(path):
    with _direct.open(args.server + path, timeout=3) as r:
        return json.loads(r.read())

def server_post(path, body, ctype):
    req = urllib.request.Request(args.server + path, data=body, headers={"Content-Type": ctype})
    with _direct.open(req, timeout=3) as r:
        data = r.read()
        return json.loads(data) if data else {}

class Sender(threading.Thread):
    """Sends readings and pictures in the background so the camera loop never waits."""
    daemon = True
    def __init__(self):
        super().__init__(name="sender")
        self.q = queue.Queue(maxsize=30)
        self.commands = deque()
        self.auto_switch = True
        self.ok = None
    def put(self, kind, payload, extra=None):
        try:
            self.q.put_nowait((kind, payload, extra))
        except queue.Full:
            pass   # drop a picture rather than fall behind
    def run(self):
        while True:
            kind, payload, extra = self.q.get()
            try:
                if kind == "frame":
                    server_post(f"/api/ingest/frame?cam={extra}", payload, "image/jpeg")
                else:
                    resp = server_post("/api/ingest/reading", json.dumps(payload).encode(), "application/json")
                    self.commands.extend(resp.get("commands", []))
                    self.auto_switch = resp.get("auto_switch", True)
                if self.ok is not True:
                    print("[OptiLamp] connected to", args.server)
                self.ok = True
            except Exception as ex:
                if self.ok is not False:
                    print(f"[OptiLamp] can't reach {args.server} ({ex}). Is python app.py running? Retrying quietly.")
                self.ok = False


# ---------------- cameras ----------------
class Camera(threading.Thread):
    """Reads a camera in the background and keeps only the newest picture."""
    daemon = True
    def __init__(self, name, src):
        super().__init__(name=f"cam-{name}")
        self.label, self.src = name, (int(src) if str(src).isdigit() else src)
        self.frame, self.n, self.last = None, 0, 0.0
        self.lock = threading.Lock()
        self.alive = True
    def run(self):
        while self.alive:
            cap = cv2.VideoCapture(self.src)
            if not cap.isOpened():
                print(f"[{self.label} camera] can't open {self.src}, retrying in 3 s")
                time.sleep(3); continue
            print(f"[{self.label} camera] connected: {self.src}")
            is_file = isinstance(self.src, str) and not self.src.startswith("http")
            gap = 1.0 / (cap.get(cv2.CAP_PROP_FPS) or 15) if is_file else 0
            while self.alive:
                if gap:
                    time.sleep(gap)          # play video files at their real speed
                ok, f = cap.read()
                if not ok:
                    if is_file:
                        self.alive = False      # a video file ended
                    break
                with self.lock:
                    self.frame, self.n, self.last = f, self.n + 1, time.time()
            cap.release()
            time.sleep(1)
    def get(self):
        with self.lock:
            return self.frame, self.n
    @property
    def live(self):
        return time.time() - self.last < 3


def main():
    global EAR_T, MAR_YAWN
    sender = None
    bottom_src, top_src = args.source, args.top
    if not args.no_server:
        try:
            conf = server_get("/api/monitor/config")
            bottom_src = bottom_src or conf.get("bottom_url", "")
            top_src = top_src or conf.get("top_url", "")
            print("[OptiLamp] camera addresses from Settings:", bottom_src or "(none)", "/", top_src or "(none)")
        except Exception:
            print(f"[OptiLamp] {args.server} not answering yet; readings will be sent once it is running.")
        sender = Sender(); sender.start()
    bottom_src = bottom_src or "0"
    cams = {"bottom": Camera("bottom", bottom_src)}
    if top_src:
        cams["top"] = Camera("top", top_src)
    for c in cams.values():
        c.start()

    mesh = mp.solutions.face_mesh.FaceMesh(max_num_faces=1, min_detection_confidence=0.5,
                                           min_tracking_confidence=0.5)
    # separate checker for the camera that is not in use (no tracking state shared)
    peek = mp.solutions.face_detection.FaceDetection(model_selection=0, min_detection_confidence=0.5)
    yolo = None
    try:
        from ultralytics import YOLO
        yolo = YOLO(args.model)
    except Exception as ex:
        print(f"[!] YOLO model not loaded ({ex}). Running face-only (no activity).")
    phone_yolo = None
    try:
        from ultralytics import YOLO
        phone_yolo = YOLO(args.phone_model)       # COCO model: class 67 = cell phone
    except Exception as ex:
        print(f"[!] Phone model not loaded ({ex}).")

    t0 = time.time()
    closed_hist = deque()              # (time, eye_closed)
    closed_since = yawn_since = None
    last_yawn = -1e9
    yawn_count = 0
    yawn_active = False
    acts = deque()                     # (time, label)
    raw_act, frame_i = None, 0
    calib, calib_until = [], 0.0
    ycalib_until, ypeak = 0.0, 0.0
    mar_hist = deque()
    last_print = 0.0
    logf = open(args.log, "w", newline="")
    log = csv.writer(logf)
    log.writerow(["time", "state", "yawn", "yawn_count", "activity", "concentrating",
                  "ear", "mar", "perclos", "camera"])

    active, manual = "bottom", False
    no_face_since = None               # active camera lost the face
    bottom_back_since = None           # bottom camera sees a face again (while on top)
    last_peek = last_sent = last_other_sent = 0.0
    seen_n = {k: -1 for k in cams}

    def face_in(img):
        r = peek.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        return bool(r.detections)

    def send_frame(img, cam):
        if sender is None:
            return
        h, w = img.shape[:2]
        if w > 640:
            img = cv2.resize(img, (640, int(h * 640 / w)))
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            sender.put("frame", jpg.tobytes(), cam)

    while any(c.alive for c in cams.values()):
        frame, n = cams[active].get()
        if frame is None or n == seen_n[active]:
            time.sleep(0.005)
            if active == "top" and not cams["top"].live and cams["bottom"].live:
                active = "bottom"        # top camera dropped out
            continue
        seen_n[active] = n
        frame = frame.copy()
        now = time.time(); frame_i += 1
        h, w = frame.shape[:2]

        # ---------- website buttons (calibrate) ----------
        while sender is not None and sender.commands:
            c = sender.commands.popleft()
            if c.get("cmd") == "calibrate" and c.get("what") == "yawn":
                ycalib_until, ypeak = now + 3.0, 0.0; print("Calibrating yawn (from the website)")
            elif c.get("cmd") == "calibrate":
                calib, calib_until = [], now + 3.0; print("Calibrating eyes (from the website)")

        # ---------- activity (YOLO) ----------
        if (yolo is not None or phone_yolo is not None) and frame_i % YOLO_EVERY == 0:
            found = set()
            if yolo is not None:
                r = yolo(frame, conf=YOLO_CONF, verbose=False)[0]
                found |= {r.names[int(c)] for c in r.boxes.cls}
            if phone_yolo is not None:
                r2 = phone_yolo(frame, conf=0.35, classes=[67], verbose=False)[0]
                if len(r2.boxes.cls) > 0: found.add("phone_use")
            raw_act = next((k for k in PRIORITY if k in found), None)
            acts.append((now, raw_act))
        while acts and now - acts[0][0] > ACT_SMOOTH_S: acts.popleft()
        activity = Counter(a for _, a in acts).most_common(1)[0][0] if acts else None

        # ---------- face: eyes + mouth ----------
        res = mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        state, e, m, perclos = "NO FACE", 0.0, 0.0, 0.0
        if res.multi_face_landmarks:
            lm = res.multi_face_landmarks[0].landmark
            p = np.array([(l.x * w, l.y * h) for l in lm])
            e = (ear(p, L_EYE) + ear(p, R_EYE)) / 2
            m = mar(p)
            mar_hist.append((now, m))
            while mar_hist and now - mar_hist[0][0] > 5.0: mar_hist.popleft()
            if now < ycalib_until:                      # yawn calibration
                ypeak = max(ypeak, m)
            elif ypeak > 0:
                MAR_YAWN = max(0.25, 0.6 * ypeak); ypeak = 0.0
                print(f"Calibrated yawn threshold = {MAR_YAWN:.3f}")

            if now < calib_until:
                calib.append(e); state = "CALIBRATING"
            else:
                if calib:
                    EAR_T = 0.75 * float(np.mean(calib)); calib = []
                    print(f"Calibrated EAR threshold = {EAR_T:.3f}")
                closed = e < EAR_T
                closed_hist.append((now, closed))
                while closed_hist and now - closed_hist[0][0] > PERCLOS_WIN: closed_hist.popleft()
                perclos = sum(c for _, c in closed_hist) / max(len(closed_hist), 1)
                closed_since = (closed_since or now) if closed else None
                micro = closed_since is not None and now - closed_since >= MICROSLEEP_S
                warmed = now - t0 >= 10.0                       # need some history for PERCLOS
                state = "DROWSY" if (micro or (warmed and perclos > PERCLOS_T)) else "AWAKE"

                # yawn (independent of state and activity)
                yawn_since = (yawn_since or now) if m > MAR_YAWN else None
                if yawn_since and now - yawn_since >= YAWN_SEC and not yawn_active:
                    yawn_active, yawn_count, last_yawn = True, yawn_count + 1, now
                if yawn_since is None: yawn_active = False
                if yawn_since and now - yawn_since >= YAWN_SEC: last_yawn = now
        else:
            closed_since = yawn_since = None
        yawning = now - last_yawn < YAWN_HOLD
        concentrating = state == "AWAKE" and activity in ("reading", "writing")

        # ---------- bottom camera blocked? let the top camera take over ----------
        auto = (sender.auto_switch if sender is not None else True) and "top" in cams and not manual
        face_now = state not in ("NO FACE",)
        no_face_since = None if face_now else (no_face_since or now)
        if auto and now - last_peek > 0.5:
            last_peek = now
            if active == "bottom" and no_face_since and now - no_face_since >= BLOCKED_S and cams["top"].live:
                tf, _ = cams["top"].get()
                if tf is not None and face_in(tf):
                    active, bottom_back_since, no_face_since = "top", None, None
                    closed_since = yawn_since = None
                    print(f"{time.strftime('%H:%M:%S')} | bottom camera blocked -> TOP camera took over")
            elif active == "top":
                bf, _ = cams["bottom"].get()
                if bf is not None and cams["bottom"].live and face_in(bf):
                    bottom_back_since = bottom_back_since or now
                    if now - bottom_back_since >= BACK_S:
                        active, bottom_back_since, no_face_since = "bottom", None, None
                        closed_since = yawn_since = None
                        print(f"{time.strftime('%H:%M:%S')} | bottom camera clear -> back to BOTTOM camera")
                else:
                    bottom_back_since = None

        # ---------- display / log ----------
        bad = state == "DROWSY" or yawning or activity == "phone_use"
        col = (0, 0, 255) if bad else (0, 200, 0)
        lines = [f"STATE: {state}", f"YAWN: {'YES' if yawning else 'no'}  (count {yawn_count})",
                 f"ACTIVITY: {LABEL[activity]}" + ("  -> CONCENTRATING" if concentrating else ""),
                 f"EAR {e:.2f} (T {EAR_T:.2f})  MAR {m:.2f} (T {MAR_YAWN:.2f}, 5s peak {max([v for _, v in mar_hist], default=0):.2f})  PERCLOS {perclos:.2f}",
                 f"CAMERA: {active.upper()}{' (backup, bottom blocked)' if active == 'top' else ' (main)'}"]
        if now < ycalib_until: lines.append("YAWN CALIBRATION: yawn widely now!")
        shown = frame.copy()
        for i, t in enumerate(lines):
            cv2.putText(shown, t, (10, 30 + 28 * i), cv2.FONT_HERSHEY_SIMPLEX,
                        0.7 if i < 3 else 0.5, col if i < 3 else (255, 255, 255), 2)
        if now - last_sent >= 1.0 / SEND_FPS:
            last_sent = now
            send_frame(shown, active)
        other = "top" if active == "bottom" else "bottom"
        if other in cams and now - last_other_sent >= 1.0:
            last_other_sent = now
            of, _ = cams[other].get()
            if of is not None:
                send_frame(of, other)
        if not args.no_window:
            cv2.imshow("OptiLamp monitor", shown)
            k = cv2.waitKey(1) & 0xFF
            if k == ord("q"): break
            if k == ord("c"): calib, calib_until = [], now + 3.0
            if k == ord("y"): ycalib_until, ypeak = now + 3.0, 0.0
            if k == ord("t") and "top" in cams:
                active = "top" if active == "bottom" else "bottom"; manual = active == "top"
                print("Camera switched by hand to", active.upper())

        if now - last_print >= 1.0:
            last_print = now
            ts = time.strftime("%H:%M:%S")
            print(f"{ts} | {state} | yawn: {'yes' if yawning else 'no'} | "
                  f"{LABEL[activity]}{' (concentrating)' if concentrating else ''} | {active} camera")
            log.writerow([ts, state, int(yawning), yawn_count, LABEL[activity],
                          int(concentrating), f"{e:.3f}", f"{m:.3f}", f"{perclos:.3f}", active])
            logf.flush()
            if sender is not None:
                sender.put("reading", {"time": ts, "state": state, "yawn": int(yawning), "yawn_count": yawn_count,
                                       "activity": LABEL[activity], "concentrating": int(concentrating),
                                       "ear": round(e, 3), "mar": round(m, 3), "perclos": round(perclos, 3),
                                       "camera": active, "blocked": active == "top"})

    for c in cams.values():
        c.alive = False
    logf.close(); cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
