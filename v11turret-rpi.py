from ultralytics import YOLO
import cv2
import numpy as np
import subprocess
import socket
import time
import serial
import glob
import sys
import os
import threading
import queue
import select
import termios
import tty




## Host-side tracker. Works with the v6tune / v7slew sketches in firmware/.
## Board and network setup: docs/setup.md


# =========================================================
# CONFIGURATION
# =========================================================
USB_CAMERA_INDEX = 1
LAPTOP_CAMERA_INDEX = 0
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720
WINDOW_NAME = "Target Center Extraction"
MODEL_PATH = "models/yolov8m.pt"      # (n,m,l,xl)  # yolov8n = smoother/faster control loop  # run from repo root
IMG_SIZE = 640

# GStreamer output
ENABLE_GSTREAM_STREAM = False
SHOW_LOCAL_WINDOW = True   # Set True only if you have a local display attached to the Jetson
LAPTOP_IP = "127.0.0.1"      # set to your laptop IP when ENABLE_GSTREAM_STREAM is True
GSTREAM_PORT = 5000
OUTPUT_FPS = 15
SHOW_DEBUG_OVERLAY = False      # False = clean video
SHOW_HELP_OVERLAY = True        # Small bottom status text
ENABLE_TERMINAL_KEYS = True     # Keyboard commands in terminal/headless/GStreamer mode



# Modes
USE_TRACKING = True     # Enable SORT tracking for persistent IDs (no re-identification)
USE_REID = True
RETICLE_DEFAULT = "crosshair"   # "crosshair" or "chevron"
TRACK_CLASS_NAME = "person"
USE_PERSON_MEMORY = True        # Enable lightweight re-identification
FRAME_SKIP = 1                 # Process every Nth frame (1=no skip, 2=process every 2nd)
MAX_FRAMES_LOST = 90            # Very generous timeout (~3 sec at 30fps)
REACQ_SEARCH_RADIUS = 250       # Large search area - adjust based on frame size
LIVE_TUNING = False           # Enable OpenCV sliders for live tuning of control parameters
serial_queue = queue.Queue(maxsize=1) #only keep latest command to prevent backlog
SEARCH_CMD_X = 4
SEARCH_CMD_Y = 0
SEARCH_SWITCH_TIME = 2.0
ENABLE_SEARCH_WHEN_NO_TARGET = True
SEARCH_TILT_STEP_CMD = 3
SEARCH_TILT_STEP_TIME = SEARCH_SWITCH_TIME*2

# Deadband / deadzone around the frame center
DEADBAND_X = 40
DEADBAND_Y = 40
# Laser deadband is slightly larger to prevent jitter when near center
LASER_DEADBAND_X = int(DEADBAND_X * 1.5)
LASER_DEADBAND_Y = int(DEADBAND_Y * 1.5)

# =========================================================
# TUNING THROTTLES: 0 to 100 percent
# =========================================================
# SPEED_THROTTLE: overall tracking command strength. Higher = faster catch-up.
# TWITCH_THROTTLE: responsiveness to new YOLO error. Higher = quicker but more jitter.
# EDGE_AGGRESSION_THROTTLE: extra power when target is far from center.
# STABILITY_THROTTLE: hard center hold / anti-jitter. Higher = calmer near center.
# COMMAND_RATE_THROTTLE: how often Jetson sends servo commands. Higher = more updates.
SPEED_THROTTLE = 80   
TWITCH_THROTTLE = 50
EDGE_AGGRESSION_THROTTLE = 75
STABILITY_THROTTLE = 50
COMMAND_RATE_THROTTLE = 100

# =========================================================
# PD CONTROLLER TUNING
# =========================================================
USE_PD_CONTROL = True

KP_X = 0.018     #PUSH X
KD_X = 0.12      #BRAKE X

KP_Y = 0.018
KD_Y = 0.12

MIN_LOST_TIME = 2.0 # seconds before senidng center

def clamp_pct(x):
    return max(0, min(100, int(x)))

def lerp_pct(low, high, pct):
    pct = clamp_pct(pct) / 100.0
    return low + (high - low) * pct

# Derived Jetson control values
JETSON_ALPHA = lerp_pct(0.08, 0.35, TWITCH_THROTTLE)
JETSON_CURVE_POWER = lerp_pct(2.6, 1.25, EDGE_AGGRESSION_THROTTLE)
JETSON_MAX_CMD_X = int(lerp_pct(3, 14, SPEED_THROTTLE))
JETSON_MAX_CMD_Y = int(lerp_pct(3, 14, SPEED_THROTTLE))
JETSON_HARD_STOP_X = int(lerp_pct(8, 32, STABILITY_THROTTLE))
JETSON_HARD_STOP_Y = int(lerp_pct(6, 24, STABILITY_THROTTLE))
SERIAL_SEND_RATE = lerp_pct(0.045, 0.010, COMMAND_RATE_THROTTLE)





def nothing(x):
    pass

def setup_tuning_sliders():
    cv2.namedWindow(WINDOW_NAME)
    cv2.createTrackbar("Speed", WINDOW_NAME, SPEED_THROTTLE, 100, nothing)
    cv2.createTrackbar("Twitch", WINDOW_NAME, TWITCH_THROTTLE, 100, nothing)
    cv2.createTrackbar("Edge", WINDOW_NAME, EDGE_AGGRESSION_THROTTLE, 100, nothing)
    cv2.createTrackbar("Stability", WINDOW_NAME, STABILITY_THROTTLE, 100, nothing)
    cv2.createTrackbar("DeadX", WINDOW_NAME, DEADBAND_X, 80, nothing)
    cv2.createTrackbar("DeadY", WINDOW_NAME, DEADBAND_Y, 80, nothing)


def serial_worker(ser):
    while True:
        msg = serial_queue.get()
        if msg is None: break # Exit signal
        try:
            ser.write(msg.encode("utf-8"))
        except Exception as e:
            print(f"Serial worker error: {e}")




def update_live_tuning():
    global SPEED_THROTTLE, TWITCH_THROTTLE, EDGE_AGGRESSION_THROTTLE
    global STABILITY_THROTTLE, DEADBAND_X, DEADBAND_Y
    global LASER_DEADBAND_X, LASER_DEADBAND_Y
    global JETSON_ALPHA, JETSON_CURVE_POWER
    global JETSON_MAX_CMD_X, JETSON_MAX_CMD_Y
    global JETSON_HARD_STOP_X, JETSON_HARD_STOP_Y
    global SERIAL_SEND_RATE
    
    SERIAL_SEND_RATE = lerp_pct(0.045, 0.010, COMMAND_RATE_THROTTLE)
    SPEED_THROTTLE = cv2.getTrackbarPos("Speed", WINDOW_NAME)
    TWITCH_THROTTLE = cv2.getTrackbarPos("Twitch", WINDOW_NAME)
    EDGE_AGGRESSION_THROTTLE = cv2.getTrackbarPos("Edge", WINDOW_NAME)
    STABILITY_THROTTLE = cv2.getTrackbarPos("Stability", WINDOW_NAME)
    DEADBAND_X = cv2.getTrackbarPos("DeadX", WINDOW_NAME)
    DEADBAND_Y = cv2.getTrackbarPos("DeadY", WINDOW_NAME)

    LASER_DEADBAND_X = int(DEADBAND_X * 1.5)
    LASER_DEADBAND_Y = int(DEADBAND_Y * 1.5)

    JETSON_ALPHA = lerp_pct(0.08, 0.35, TWITCH_THROTTLE)
    JETSON_CURVE_POWER = lerp_pct(2.6, 1.25, EDGE_AGGRESSION_THROTTLE)
    JETSON_MAX_CMD_X = int(lerp_pct(2, 10, SPEED_THROTTLE))
    JETSON_MAX_CMD_Y = int(lerp_pct(2, 10, SPEED_THROTTLE))
    JETSON_HARD_STOP_X = int(lerp_pct(8, 32, STABILITY_THROTTLE))
    JETSON_HARD_STOP_Y = int(lerp_pct(6, 24, STABILITY_THROTTLE))
# =========================================================
# SERIAL CONFIG (Jetson -> Nano ESP32)
# =========================================================
SERIAL_PORT = "/dev/ttyACM0"    # preferred first, then auto-scan for any Arduino/Nano devices
SERIAL_BAUD = 115200
ENABLE_SERIAL = True
# =========================================================
# SERIAL CONFIG Jetson <-> Raspberry Pi UART
# =========================================================
ENABLE_RPI_UART = True
RPI_SERIAL_PORT = "/dev/ttyTHS1"   # Jetson UART port, may be /dev/ttyTHS0 or /dev/ttyS0
RPI_SERIAL_BAUD = 9600
# SERIAL_SEND_RATE is derived from COMMAND_RATE_THROTTLE above

# =========================================================
# command socket - headless
# =========================================================
def create_command_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", 6001))
    sock.setblocking(False)
    return sock


# =========================================================
# SERIAL
# =========================================================
def open_serial():
    if not ENABLE_SERIAL:
        return None

    candidate_ports = []

    # Try preferred port first
    if SERIAL_PORT:
        candidate_ports.append(SERIAL_PORT)

    # Then auto-scan common Arduino/Nano ports
    candidate_ports += sorted(glob.glob("/dev/ttyACM*"))
    candidate_ports += sorted(glob.glob("/dev/ttyUSB*"))

    # Remove duplicates while preserving order
    candidate_ports = list(dict.fromkeys(candidate_ports))

    print("[SERIAL] Searching ports:")
    for p in candidate_ports:
        print(f"  - {p}")

    for port in candidate_ports:
        try:
            ser = serial.Serial(port, SERIAL_BAUD, timeout=1)
            time.sleep(2)
            print(f"[SERIAL] Opened {port} @ {SERIAL_BAUD}")
            return ser

        except Exception as e:
            print(f"[SERIAL] Failed {port}: {e}")

    print("[FATAL] Could not connect to Nano ESP32.")
    print("[FATAL] Check USB cable, board power, and close Arduino Serial Monitor.")
    sys.exit(1)

def open_rpi_uart():
    if not ENABLE_RPI_UART:
        return None

    candidate_ports = [
        RPI_SERIAL_PORT,
        "/dev/ttyTHS1",
        "/dev/ttyTHS0",
        "/dev/ttyS0",
    ]

    candidate_ports = list(dict.fromkeys(candidate_ports))

    print("[RPI UART] Searching ports:")
    for p in candidate_ports:
        print(f"  - {p}")

    for port in candidate_ports:
        try:
            rpi_ser = serial.Serial(port, RPI_SERIAL_BAUD, timeout=0)
            time.sleep(1)
            print(f"[RPI UART] Opened {port} @ {RPI_SERIAL_BAUD}")
            return rpi_ser
        except Exception as e:
            print(f"[RPI UART] Failed {port}: {e}")

    print("[WARNING] Could not open Raspberry Pi UART.")
    return None

def send_serial_cmd(ser, cmd_x, cmd_y, state):
    if ser is None: return
    now = time.time()
    if now - state["last_serial_send"] < SERIAL_SEND_RATE:
        return
    

    state["last_cmd_x_sent"] = cmd_x
    msg = f"CMD_X={cmd_x},CMD_Y={cmd_y}\n"

    try:
        if not serial_queue.full():
            serial_queue.put_nowait(msg)
        state["last_serial_send"] = now
    except queue.Full:
        pass




# =========================================================
# PERSON EMBEDDING (Lightweight Re-ID)
# =========================================================
def extract_person_embedding(frame, bbox):
    """Extract color histogram as person signature for re-identification"""
    x1, y1, x2, y2 = bbox
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(frame.shape[1], x2), min(frame.shape[0], y2)

    if x2 <= x1 or y2 <= y1:
        return None

    roi = frame[y1:y2, x1:x2]
    hist = cv2.calcHist([roi], [0, 1, 2], None, [8, 8, 8],
                        [0, 256, 0, 256, 0, 256])
    return cv2.normalize(hist, hist).flatten()


def compare_embeddings(emb1, emb2, threshold=0.3):
    """Compare two embeddings using Bhattacharyya distance"""
    if emb1 is None or emb2 is None:
        return 1.0
    distance = cv2.compareHist(emb1, emb2, cv2.HISTCMP_BHATTACHARYYA)
    return distance < threshold


# =========================================================
# RETICLE DRAWING
# =========================================================
def draw_reticle_chevron(frame):
    h, w = frame.shape[:2]
    cx = w // 2
    cy = h // 2
    red = (0, 0, 255)

    cv2.circle(frame, (cx, cy), 2, red, -1)

    chevron_width = 18
    chevron_height = 12
    thickness = 2

    left_pt = (cx - chevron_width, cy + chevron_height)
    top_pt = (cx, cy - chevron_height)
    right_pt = (cx + chevron_width, cy + chevron_height)

    cv2.line(frame, left_pt, top_pt, red, thickness)
    cv2.line(frame, top_pt, right_pt, red, thickness)

    gap = 25
    line_len = 30
    cv2.line(frame, (cx - gap - line_len, cy), (cx - gap, cy), red, 2)
    cv2.line(frame, (cx + gap, cy), (cx + gap + line_len, cy), red, 2)

    cv2.line(frame, (cx, cy + 18), (cx, cy + 40), red, 2)
    return frame


def draw_reticle_crosshair(frame):
    h, w = frame.shape[:2]
    cx = w // 2
    cy = h // 2
    red = (0, 0, 255)

    cv2.circle(frame, (cx, cy), 3, red, -1)
    cv2.line(frame, (cx - 40, cy), (cx - 10, cy), red, 2)
    cv2.line(frame, (cx + 10, cy), (cx + 40, cy), red, 2)
    cv2.line(frame, (cx, cy - 40), (cx, cy - 10), red, 2)
    cv2.line(frame, (cx, cy + 10), (cx, cy + 40), red, 2)
    return frame


# =========================================================
# CAMERA / OUTPUT SETUP
# =========================================================
def open_camera():
    print("Starting camera...")

    cap = cv2.VideoCapture(USB_CAMERA_INDEX, cv2.CAP_V4L2)
    if not cap.isOpened():
        print("USB camera not available, switching to laptop camera...")
        cap.release()
        cap = cv2.VideoCapture(LAPTOP_CAMERA_INDEX, cv2.CAP_V4L2)

    if not cap.isOpened():
        raise RuntimeError("No camera available")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

    ret, _ = cap.read()
    if not ret:
        cap.release()
        raise RuntimeError("Initial camera read failed")

    print("Camera ready.")
    actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"Camera actual resolution: {actual_w}x{actual_h}")

    return cap, actual_w, actual_h

#changed gst_cmd
def open_gstream_writer(width, height):
    # Replace the existing gst_cmd list with this:
    gst_cmd = [
        "gst-launch-1.0",
        "-v",
        "fdsrc",
        f"blocksize={width * height * 3}",
        "!",
        "rawvideoparse",
        "format=bgr",
        f"width={width}",
        f"height={height}",
        f"framerate={OUTPUT_FPS}/1",
        "!",
        "videoconvert",
        "!",
        "x264enc",
        "tune=zerolatency",
        "speed-preset=ultrafast",
        "bitrate=2500",
        "key-int-max=15",
        "!",
        "rtph264pay",
        "config-interval=1",
        "pt=96",
        "!",
        "udpsink",
        f"host={LAPTOP_IP}",
        f"port={GSTREAM_PORT}",
        "sync=false",
        "async=false",
    ]

    proc = subprocess.Popen(
        gst_cmd,
        stdin=subprocess.PIPE,
        stderr=None,
        bufsize=0,
    )

    if proc.stdin is None:
        raise RuntimeError("Failed to open GStreamer subprocess stdin")

    return proc


# =========================================================
# MODEL SETUP
# =========================================================
def load_model():
    print("Loading model...")
    engine_path = MODEL_PATH.replace(".pt", ".engine")
    
    # If the engine doesn't exist, create it (takes a few minutes the first time)
    if not os.path.exists(engine_path):
        print("TensorRT engine not found. Exporting... (this will take a while)")
        tmp_model = YOLO(MODEL_PATH)
        tmp_model.export(format="engine", device=0, half=True)
    
    model = YOLO(engine_path, task="detect")
    print(f"Model loaded from {engine_path}")
    return model


# =========================================================
# TRACKER / RESULT HELPERS
# =========================================================
def run_model(model, frame, state):
    """Run model with frame skipping"""
    state["frame_count"] = state.get("frame_count", 0) + 1

    if state["frame_count"] % FRAME_SKIP != 0:
        return state.get("last_results")

    if not USE_TRACKING:
        results = model(
            frame,
            imgsz=IMG_SIZE,
            verbose=False,
            conf=0.6,
        )
        state["last_results"] = results
        return results

    tracker_name = "models/botsort_reid.yaml" if USE_REID else "botsort.yaml"
    results = model.track(
        frame,
        persist=True,
        imgsz=IMG_SIZE,
        verbose=False,
        tracker=tracker_name,
        conf=0.6,
    )
    state["last_results"] = results
    return results


def extract_person_tracks(result, model):
    """Extract person detections with aspect ratio filtering"""
    person_tracks = []
    boxes = result.boxes

    if boxes is None or len(boxes) == 0:
        return person_tracks

    ids = boxes.id

    for i, box in enumerate(boxes):
        cls = int(box.cls[0])
        label = model.names[cls]
        if label != TRACK_CLASS_NAME:
            continue

        x1, y1, x2, y2 = box.xyxy[0]
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        width = x2 - x1
        height = y2 - y1



        ######FILTERING FOR TALL RECTANGLES - can adjust or remove as needed. This is to prevent weird wide boxes from being selected as targets, which can cause erratic movement. The aspect ratio filter is also helpful for re-identification, since a person should have a somewhat consistent aspect ratio across frames.
        # if width < 40 or height < 60:
        #     continue

        # aspect_ratio = height / (width + 1)
        # if aspect_ratio < 0.6 or aspect_ratio > 4.5:
        #     continue

        area = max(1, width * height)

        track_id = None
        if ids is not None:
            raw_id = ids[i]
            if raw_id is not None:
                track_id = int(raw_id)

        person_tracks.append({
            "id": track_id,
            "box": (x1, y1, x2, y2),
            "area": area,
            "width": width,
            "height": height,
        })

    person_tracks.sort(key=lambda item: item["area"], reverse=True)
    return person_tracks


def select_target(person_tracks, state):
    """Select target with re-identification logic"""
    selected_target = None
    locked_target_visible = False

    if len(person_tracks) == 0:
        if state["target_locked"] and state["locked_id"] is not None:
            state["frames_lost"] = state.get("frames_lost", 0) + 1
            if state["frames_lost"] > MAX_FRAMES_LOST:
                state["target_locked"] = False
                state["locked_id"] = None
                state["last_locked_position"] = None
                state["locked_embedding"] = None
        return selected_target, locked_target_visible

    if state["target_locked"] and state["locked_id"] is not None:
        for item in person_tracks:
            if item["id"] == state["locked_id"]:
                selected_target = item
                locked_target_visible = True
                state["frames_lost"] = 0
                x1, y1, x2, y2 = item["box"]
                state["last_locked_position"] = ((x1 + x2) // 2, (y1 + y2) // 2)
                state["locked_bbox_width"] = item.get("width", x2 - x1)
                state["locked_bbox_height"] = item.get("height", y2 - y1)
                if USE_PERSON_MEMORY:
                    state["locked_embedding"] = extract_person_embedding(
                        state.get("current_frame"), item["box"]
                    )
                break

        if not locked_target_visible and state.get("last_locked_position"):
            last_x, last_y = state["last_locked_position"]
            candidates = []

            for item in person_tracks:
                x1, y1, x2, y2 = item["box"]
                cx = (x1 + x2) // 2
                cy = (y1 + y2) // 2
                distance = ((cx - last_x) ** 2 + (cy - last_y) ** 2) ** 0.5

                if distance < REACQ_SEARCH_RADIUS:
                    width = item.get("width", x2 - x1)
                    height = item.get("height", y2 - y1)
                    locked_width = state.get("locked_bbox_width", width)
                    locked_height = state.get("locked_bbox_height", height)

                    size_ratio = min(width, height) / (max(locked_width, locked_height) + 1)
                    if not (0.6 < size_ratio < 1.5):
                        continue

                    appearance_score = 1.0
                    if USE_PERSON_MEMORY and state.get("locked_embedding") is not None:
                        current_embedding = extract_person_embedding(
                            state.get("current_frame"), item["box"]
                        )
                        if current_embedding is not None:
                            appearance_score = cv2.compareHist(
                                state["locked_embedding"],
                                current_embedding,
                                cv2.HISTCMP_BHATTACHARYYA
                            )

                    proximity_score = distance / REACQ_SEARCH_RADIUS
                    combined_score = (proximity_score * 0.5) + (appearance_score * 0.5)
                    candidates.append((combined_score, item, distance))

            if candidates:
                candidates.sort(key=lambda x: x[0])
                _, reacquired, best_distance = candidates[0]
                selected_target = reacquired
                state["locked_id"] = reacquired["id"]
                locked_target_visible = True
                state["frames_lost"] = 0
                x1, y1, x2, y2 = reacquired["box"]
                state["last_locked_position"] = ((x1 + x2) // 2, (y1 + y2) // 2)
                state["locked_bbox_width"] = reacquired.get("width", x2 - x1)
                state["locked_bbox_height"] = reacquired.get("height", y2 - y1)
                if USE_PERSON_MEMORY:
                    state["locked_embedding"] = extract_person_embedding(
                        state.get("current_frame"), reacquired["box"]
                    )
                print(f"[REACQUIRED] ID {reacquired['id']} at distance {best_distance:.1f}px")
    else:
        if state["target_index"] >= len(person_tracks):
            state["target_index"] = 0
        selected_target = person_tracks[state["target_index"]]

    return selected_target, locked_target_visible




def read_serial_debug(ser):
    if ser is None:
        return

    try:
        while ser.in_waiting > 0:
            line = ser.readline().decode("utf-8", errors="ignore").strip()
            if line:
                print(f"[NANO] {line}")
    except Exception as e:
        print(f"[SERIAL READ ERROR] {e}")


# =========================================================
# DRAWING / UI HELPERS
# =========================================================
def draw_tracking_overlay(annotated, selected_target, state):
    h, w = annotated.shape[:2]
    fx = w // 2
    fy = h // 2

    if state["reticle_mode"] == "crosshair":
        annotated = draw_reticle_crosshair(annotated)
    else:
        annotated = draw_reticle_chevron(annotated)

    if state["tracking_enabled"] and selected_target is not None:
        x1, y1, x2, y2 = selected_target["box"]
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2

        # --- raw error ---
        error_x = cx - fx
        error_y = cy - fy
        alpha = JETSON_ALPHA  # lower = smoother, higher = more responsive

        state["smooth_error_x"] = (
            alpha * error_x + (1 - alpha) * state.get("smooth_error_x", error_x)
        )

        state["smooth_error_y"] = (
            alpha * error_y + (1 - alpha) * state.get("smooth_error_y", error_y)
        )

        smooth_error_x = int(state["smooth_error_x"])
        smooth_error_y = int(state["smooth_error_y"])

        # Hard stop near center. This kills YOLO box jitter when already aimed.
        if abs(smooth_error_x) < JETSON_HARD_STOP_X:
            smooth_error_x = 0
        if abs(smooth_error_y) < JETSON_HARD_STOP_Y:
            smooth_error_y = 0

        if USE_PD_CONTROL:
            cmd_x = pd_command(
                smooth_error_x,
                "x",
                state,
                DEADBAND_X,
                JETSON_MAX_CMD_X,
                KP_X,
                KD_X
            )

            cmd_y = pd_command(
                smooth_error_y,
                "y",
                state,
                DEADBAND_Y,
                JETSON_MAX_CMD_Y,
                KP_Y,
                KD_Y
            )
        else:
            cmd_x = curved_error(smooth_error_x, DEADBAND_X, w // 2, JETSON_MAX_CMD_X)
            cmd_y = curved_error(smooth_error_y, DEADBAND_Y, h // 2, JETSON_MAX_CMD_Y)

        state["cmd_x"] = int(cmd_x)
        state["cmd_y"] = int(cmd_y)
        # --- initialize previous error if needed ---
        if "prev_error_x" not in state:
            state["prev_error_x"] = 0
            state["prev_error_y"] = 0

        # --- prediction (lead target) ---
        # predicted_error_x = error_x + (error_x - state["prev_error_x"]) * 0.1
        # predicted_error_y = error_y + (error_y - state["prev_error_y"]) * 0.1

        # --- store for next frame ---
        state["prev_error_x"] = error_x
        state["prev_error_y"] = error_y

        # --- use predicted error instead of raw ---
        # cmd_x = curved_error(predicted_error_x, DEADBAND_X, w // 2, 500) #Use for predicted error
        # cmd_y = curved_error(predicted_error_y, DEADBAND_Y, h // 2, 300)

        # cmd_x = curved_error(error_x, DEADBAND_X, w // 2, 250) #Use for raw error
        # cmd_y = curved_error(error_y, DEADBAND_Y, h // 2, 160)

        # state["cmd_x"] = cmd_x
        # state["cmd_y"] = cmd_y
        
        #laser error
        laser_on_target = (
        abs(error_x) <= LASER_DEADBAND_X and
        abs(error_y) <= LASER_DEADBAND_Y
        )

        state["laser_on_target"] = laser_on_target

        # if error_x > DEADBAND_X:
        #     pan_cmd = "PAN RIGHT"
        # elif error_x < -DEADBAND_X:
        #     pan_cmd = "PAN LEFT"
        # else:
        #     pan_cmd = "PAN HOLD"

        # if error_y > DEADBAND_Y:
        #     tilt_cmd = "TILT DOWN"
        # elif error_y < -DEADBAND_Y:
        #     tilt_cmd = "TILT UP"
        # else:
        #     tilt_cmd = "TILT HOLD"

        #Drawing of deadzone
        cv2.rectangle(
            annotated,
            (fx - DEADBAND_X, fy - DEADBAND_Y),
            (fx + DEADBAND_X, fy + DEADBAND_Y),
            (255, 255, 0),
            1,
        )
        #Drawing of laser deadzone
        cv2.rectangle(
            annotated,
            (fx - LASER_DEADBAND_X, fy - LASER_DEADBAND_Y),
            (fx + LASER_DEADBAND_X, fy + LASER_DEADBAND_Y),
            (0, 0, 255) if laser_on_target else (0, 255, 255),
            1,)
            

        if SHOW_DEBUG_OVERLAY:
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)

            selected_id = selected_target["id"]
            cv2.putText(
                annotated,
                f"Target ID: {selected_id}",
                (x1, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )

            size = 8
            thickness = 2
            color = (0, 0, 255)
            cv2.line(annotated, (cx - size, cy - size), (cx + size, cy + size), color, thickness)
            cv2.line(annotated, (cx - size, cy + size), (cx + size, cy - size), color, thickness)

            cv2.line(annotated, (fx, fy), (cx, cy), (0, 255, 255), 2)
            

            cv2.putText(
                annotated,
                f"SPD={SPEED_THROTTLE} TW={TWITCH_THROTTLE} EDGE={EDGE_AGGRESSION_THROTTLE} STAB={STABILITY_THROTTLE} DB=({DEADBAND_X},{DEADBAND_Y})",
                (20, 90),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                annotated,
                "Trackbars: [Speed | Twitch | Edge | Stability | DeadX | DeadY]",
                (20, 140),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 255),
                1,
            )
            cv2.putText(
                annotated,
                f"alpha={JETSON_ALPHA:.2f} curve={JETSON_CURVE_POWER:.2f} maxCmd={JETSON_MAX_CMD_X}",
                (20, 115),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 255, 0),
                2,
            )
            cv2.line(annotated, (fx, fy), (fx + state["cmd_x"] * 10, fy), (255, 0, 0), 2)
            cv2.line(annotated, (fx, fy), (fx, fy + state["cmd_y"] * 10), (0, 255, 0), 2)


            # cv2.putText(
            #     annotated,
            #     f"err_x={error_x} err_y={error_y} cmd_x={state.get('cmd_x',0)} cmd_y={state.get('cmd_y',0)}",
            #     (20, 30),
            #     cv2.FONT_HERSHEY_SIMPLEX,
            #     0.7,
            #     (255, 255, 255),
            #     2,
            # )

        state["last_error_x"] = error_x
        state["last_error_y"] = error_y
    else:
        if not state["tracking_enabled"]:
            message = "Tracking OFF"
            color = (0, 0, 255)
        elif state["target_locked"] and state["locked_id"] is not None:
            frames_remaining = MAX_FRAMES_LOST - state.get("frames_lost", 0)
            message = f"SEARCHING ID {state['locked_id']}... ({frames_remaining} fr)"
            color = (0, 165, 255)
        else:
            message = "No person detected"
            color = (0, 0, 255)

        cv2.putText(
            annotated,
            message,
            (20, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            color,
            2,
        )

    lock_text = (
        f"LOCKED ID={state['locked_id']}"
        if state["target_locked"] and state["locked_id"] is not None
        else "UNLOCKED"
    )

    help_text = (
        "GStreamer stream active"
        if ENABLE_GSTREAM_STREAM and not SHOW_LOCAL_WINDOW
        else "Click video window, then: T=tracking  SPACE=lock  R=reticle  S=next  Q/ESC=quit"
    )

    if SHOW_HELP_OVERLAY:
        cv2.putText(
            annotated,
            help_text,
            (20, h - 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
        )

        cv2.putText(
            annotated,
            f"Tracking={'ON' if state['tracking_enabled'] else 'OFF'}  {lock_text}  Reticle={state['reticle_mode']}  TargetRank={state['target_index'] + 1}",
            (20, h - 15),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
        )
        if not SHOW_DEBUG_OVERLAY:
            status = "LOCK" if state["target_locked"] else "SCAN"
            laser = "LASER" if state.get("laser_on_target", False) else "SAFE"

            cv2.putText(
                annotated,
                f"{status} | {laser}",
                (20, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255) if laser == "LASER" else (255, 255, 255),
                2,
            )
    return annotated


def pd_command(err, axis, state, deadband, max_cmd, kp, kd):
    # Wider no-move zone once close to center
    if axis == "x":
        SETTLE_BAND = deadband + 10
        REARM_BAND = deadband + 28
        SOFT_ZONE = deadband * 2.0
        SOFT_MIN_SCALE = 0.45
    else:
        SETTLE_BAND = deadband + 8
        REARM_BAND = deadband + 24
        SOFT_ZONE = deadband * 2.0
        SOFT_MIN_SCALE = 0.45

    # If inside settle band, stop and mark as settled
    if abs(err) <= SETTLE_BAND:
        state[f"prev_pd_err_{axis}"] = err
        state[f"last_cmd_{axis}"] = 0
        state[f"settled_{axis}"] = True
        return 0

    # If recently settled, do not re-command until target leaves rearm band
    if state.get(f"settled_{axis}", False):
        if abs(err) < REARM_BAND:
            state[f"prev_pd_err_{axis}"] = err
            state[f"last_cmd_{axis}"] = 0
            return 0
        else:
            state[f"settled_{axis}"] = False

    prev_err = state.get(f"prev_pd_err_{axis}", err)
    d_err = err - prev_err
    state[f"prev_pd_err_{axis}"] = err

    # PD command
    cmd_float = (kp * err) + (kd * d_err)

    # Soft band, but not too weak
    distance_outside = abs(err) - deadband
    soft_scale = min(distance_outside / SOFT_ZONE, 1.0)
    soft_scale = max(soft_scale, SOFT_MIN_SCALE)

    cmd_float *= soft_scale

    cmd = int(round(cmd_float))

    # Do NOT force movement near center
    # Only force minimum when clearly outside rearm band
    if cmd == 0 and abs(err) > REARM_BAND + 10:
        cmd = 1 if err > 0 else -1

    # Block immediate sign flips near center
    last_cmd = state.get(f"last_cmd_{axis}", 0)
    if last_cmd != 0 and cmd != 0:
        if (last_cmd > 0 and cmd < 0) or (last_cmd < 0 and cmd > 0):
            if abs(err) < REARM_BAND + 15:
                cmd = 0

    cmd = max(-max_cmd, min(max_cmd, cmd))
    state[f"last_cmd_{axis}"] = cmd
    return cmd








def curved_error(err, deadband, max_err, max_cmd):
    SETTLE_BAND = deadband

    if abs(err) <= SETTLE_BAND:
        return 0

    sign = 1 if err > 0 else -1
    norm = min((abs(err) - deadband) / (max_err - deadband), 1.0)

    curved = norm ** JETSON_CURVE_POWER
    cmd = int(curved * max_cmd)

    # Only force movement when meaningfully outside deadband
    # This avoids overshoot right at the edge of the deadband.
    if abs(err) > deadband + 45 and cmd < 2:
        cmd = 2

    return sign * cmd

def start_search_pattern(state):
    old_id = state.get("locked_id")

    state["search_enabled"] = True
    state["search_old_locked_id"] = old_id

    state["target_locked"] = False
    state["locked_id"] = None
    state["last_locked_position"] = None
    state["locked_embedding"] = None
    state["locked_bbox_width"] = None
    state["locked_bbox_height"] = None
    state["frames_lost"] = 0

    last_x = state.get("last_cmd_x_sent", 0)

    # If turret was last moving/looking right, search left first.
    # If it was moving/looking left, search right first.
    if last_x > 0:
        state["search_dir"] = -1
    elif last_x < 0:
        state["search_dir"] = 1
    else:
        state["search_dir"] = -1

    state["last_search_switch"] = time.time()
    state["last_search_tilt_step"] = time.time()

    print(f"[SEARCH] ON | ignoring old target ID={old_id} | first dir={state['search_dir']}")





def handle_keypress(key, selected_target, person_tracks, state):
    if key in (ord('t'), ord('T')):
        state["tracking_enabled"] = not state["tracking_enabled"]
        print(f"[HANDLE] T toggle -> {'ON' if state['tracking_enabled'] else 'OFF'}")

    elif key == 32:  # Spacebar
        if not state["target_locked"]:
            if selected_target is not None and selected_target["id"] is not None:
                state["target_locked"] = True
                state["locked_id"] = selected_target["id"]
                x1, y1, x2, y2 = selected_target["box"]
                state["last_locked_position"] = ((x1 + x2) // 2, (y1 + y2) // 2)
                state["locked_bbox_width"] = selected_target.get("width", x2 - x1)
                state["locked_bbox_height"] = selected_target.get("height", y2 - y1)
                state["frames_lost"] = 0
                if USE_PERSON_MEMORY:
                    state["locked_embedding"] = extract_person_embedding(
                        state.get("current_frame"), selected_target["box"]
                    )
        else:
            state["target_locked"] = False
            state["locked_id"] = None
            state["last_locked_position"] = None
            state["locked_embedding"] = None
            state["locked_bbox_width"] = None
            state["locked_bbox_height"] = None
            state["frames_lost"] = 0

    elif key in (ord('r'), ord('R')):
        state["reticle_mode"] = "chevron" if state["reticle_mode"] == "crosshair" else "crosshair"

    elif key in (ord('s'), ord('S')):
        state["target_locked"] = False
        state["locked_id"] = None
        state["last_locked_position"] = None
        state["locked_embedding"] = None
        state["locked_bbox_width"] = None
        state["locked_bbox_height"] = None
        state["frames_lost"] = 0

        if len(person_tracks) > 0:
            state["target_index"] = (state["target_index"] + 1) % len(person_tracks)
            print(f"[HANDLE] NEXT target rank -> {state['target_index'] + 1}")
        else:
            print("[HANDLE] NEXT ignored: no targets")



    elif key in (ord('p'), ord('P')):
        if state.get("search_enabled", False):
            state["search_enabled"] = False
            state["search_old_locked_id"] = None
            print("[SEARCH] OFF")
        else:
            start_search_pattern(state)

def handle_rpi_uart(rpi_ser, selected_target, person_tracks, state):
    if rpi_ser is None:
        return

    try:
        while rpi_ser.in_waiting > 0:
            line = rpi_ser.readline().decode("utf-8", errors="ignore").strip()

            if not line:
                continue

            print(f"[RPI] {line}")

            if line.startswith("DIST_M="):
                value = line.split("=", 1)[1]
                try:
                    state["rpi_distance_m"] = float(value)
                except ValueError:
                    state["rpi_distance_m"] = None

            elif line == "KILL=1":
                state["tracking_enabled"] = False
                state["target_locked"] = False
                state["locked_id"] = None
                state["kill_active"] = True
                print("[RPI] KILL ACTIVE")

            elif line == "TRACK":
                handle_keypress(ord('t'), selected_target, person_tracks, state)

            elif line == "NEXT":
                handle_keypress(ord('s'), selected_target, person_tracks, state)

            elif line == "RETICLE":
                handle_keypress(ord('r'), selected_target, person_tracks, state)

            elif line == "LOCK":
                handle_keypress(32, selected_target, person_tracks, state)
            elif line == "SEARCH":
                handle_keypress(ord('p'), selected_target, person_tracks, state)

    except Exception as e:
        print(f"[RPI UART ERROR] {e}")
# =========================================================
# MAIN LOOP
# =========================================================
class TerminalKeyboard:
    def __init__(self, enabled=True):
        self.enabled = enabled and sys.stdin.isatty()
        self.old_settings = None

    def __enter__(self):
        if self.enabled:
            self.old_settings = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin.fileno())
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.enabled and self.old_settings is not None:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)

    def get_key(self):
        if not self.enabled:
            return 255

        dr, _, _ = select.select([sys.stdin], [], [], 0)
        if dr:
            ch = sys.stdin.read(1)
            if ch:
                return ord(ch)
        return 255
    

def run_detection_loop(cap, model, writer=None, cmd_sock=None, ser=None, rpi_ser=None):
    print("Starting camera loop...")
    print(f"Frame skip: {FRAME_SKIP}x, Max frames lost: {MAX_FRAMES_LOST}, Reacq radius: {REACQ_SEARCH_RADIUS}px")
    print("Controls: T=tracking | SPACE=lock | R=reticle | S=next | P=search | Q/ESC=quit")
    if ENABLE_GSTREAM_STREAM and not SHOW_LOCAL_WINDOW:
        print("[KEYBOARD] GStreamer/headless mode: click this terminal, not the video window.")
    state = {
        "tracking_enabled": True,
        "target_locked": False,
        "locked_id": None,
        "reticle_mode": RETICLE_DEFAULT,
        "target_index": 0,
        "last_error_x": 0,
        "last_error_y": 0,
        "frame_count": 0,
        "last_results": None,
        "frames_lost": 0,
        "last_locked_position": None,
        "locked_embedding": None,
        "locked_bbox_width": None,
        "locked_bbox_height": None,
        "current_frame": None,
        "last_serial_send": 0,
        "sent_center": False,
        "laser_on": False,
        "laser_on_target": False,
        "last_target_time": time.time(),
        "rpi_distance_m": None,
        "kill_active": False,
        "search_enabled": False,
        "search_dir": 1,
        "last_search_switch": time.time(),
        "last_search_tilt_step": time.time(),
        "search_old_locked_id": None,
        "last_cmd_x_sent": 0,
        "search_confirm_frames": 0,
        "search_tilt_dir": 1,
        
    }
    with TerminalKeyboard(ENABLE_TERMINAL_KEYS and (ENABLE_GSTREAM_STREAM or not SHOW_LOCAL_WINDOW)) as kb:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("Failed to read frame")
                break

            state["current_frame"] = frame
            results = run_model(model, frame, state)

            if results is None:
                continue

            result = results[0]
            annotated = frame
            person_tracks = extract_person_tracks(result, model)
            # print(f"YOLO boxes: {len(result.boxes) if result.boxes is not None else 0}, person_tracks: {len(person_tracks)}")   #YOLO box prints and person_tracks prints for debug
            selected_target, _ = select_target(person_tracks, state)
            if state.get("search_enabled", False):
                old_id = state.get("search_old_locked_id")

                new_candidates = [
                    p for p in person_tracks
                    if p.get("id") is not None and p.get("id") != old_id
                ]

                if len(new_candidates) > 0:
                    state["search_confirm_frames"] += 1
                    selected_target = None

                    if state["search_confirm_frames"] > 3:
                        selected_target = new_candidates[0]
                        state["target_index"] = next( i for i, p in enumerate(person_tracks) if p is selected_target)
                        state["search_enabled"] = False
                        state["search_old_locked_id"] = None
                        state["search_confirm_frames"] = 0
                        print("[SEARCH] New target found. Tracking unlocked.")
                else:
                    state["search_confirm_frames"] = 0
                    selected_target = None
                
            handle_rpi_uart(rpi_ser, selected_target, person_tracks, state)

            if cmd_sock:
                try:
                    data, _ = cmd_sock.recvfrom(1024)
                    cmd = data.decode().strip()

                    if cmd == "LOCK":
                        handle_keypress(32, selected_target, person_tracks, state)
                    elif cmd == "TRACK":
                        print("[UDP] TRACK recieved")
                        handle_keypress(ord('t'), selected_target, person_tracks, state)
                        print(f"[UDP] Tracking now {'ON' if state['tracking_enabled'] else 'OFF'}")

                    elif cmd == "TRACK_ON":
                        state["tracking_enabled"] = True
                        print("[TRACKING] ON")

                    elif cmd == "TRACK_OFF":
                        state["tracking_enabled"] = False
                        print("[TRACKING] OFF")
                    elif cmd == "RETICLE":
                        handle_keypress(ord('r'), selected_target, person_tracks, state)
                    elif cmd == "NEXT":
                        handle_keypress(ord('s'), selected_target, person_tracks, state)
                    elif cmd == "SEARCH":
                        handle_keypress(ord('p'), selected_target, person_tracks, state)

                    elif cmd == "SEARCH_ON":
                        start_search_pattern(state)

                    elif cmd == "SEARCH_OFF":
                        state["search_enabled"] = False
                        state["search_old_locked_id"] = None
                        print("[SEARCH] OFF")

                except BlockingIOError:
                    pass
            if LIVE_TUNING and SHOW_LOCAL_WINDOW:
                update_live_tuning()
            annotated = draw_tracking_overlay(annotated, selected_target, state)







            ############# JETSON → NANO SERIAL OUTPUT #############
            ############# Sends error values and tracking status to Nano for turret control #############
            if ser:
                now = time.time()
                target_visible = state["tracking_enabled"] and selected_target is not None

                if target_visible:
                    state["last_target_time"] = now
                    state["sent_center"] = False

                    send_serial_cmd(
                        ser,
                        state.get("cmd_x", 0),
                        state.get("cmd_y", 0),
                        state
                    )
                    if state.get("laser_on_target", False):
                        if not state.get("laser_on", False):
                            try:
                                ser.write(b"LASER=1\n")
                                print("[SERIAL OUT] LASER=1")
                                state["laser_on"] = True
                            except Exception:
                                pass
                    else:
                        if state.get("laser_on", False):
                            try:
                                ser.write(b"LASER=0\n")
                                print("[SERIAL OUT] LASER=0")
                                state["laser_on"] = False
                            except Exception:
                                pass
                    #laser on/off logic


                else:
                    #laser off logic
                    # Auto-start search after target has been lost for MIN_LOST_TIME
                    if ENABLE_SEARCH_WHEN_NO_TARGET and not state.get("search_enabled", False):
                        if now - state["last_target_time"] > MIN_LOST_TIME:
                            start_search_pattern(state)

                    # Search behavior while no target is visible
                    if ENABLE_SEARCH_WHEN_NO_TARGET and state.get("search_enabled", False):

                        if now - state.get("last_search_switch", 0) > SEARCH_SWITCH_TIME:
                            state["search_dir"] *= -1
                            state["last_search_switch"] = now

                        tilt_cmd = 0
                        if now - state.get("last_search_tilt_step", 0) > SEARCH_TILT_STEP_TIME:
                            state["search_tilt_dir"] *= -1
                            tilt_cmd = SEARCH_TILT_STEP_CMD * state["search_tilt_dir"]
                            state["last_search_tilt_step"] = now
                            print("[SEARCH] Tilt step")

                        send_serial_cmd(
                            ser,
                            SEARCH_CMD_X * state["search_dir"],
                            tilt_cmd,
                            state
                        )

                        state["sent_center"] = False

                    elif now - state["last_target_time"] > MIN_LOST_TIME:
                        if not state.get("sent_center", False):
                            try:
                                ser.write(b"CENTER\n")
                                print("[SERIAL OUT] CENTER")
                                state["sent_center"] = True
                            except Exception:
                                pass
            read_serial_debug(ser)                    
            if writer is not None and writer.poll() is not None:
                raise RuntimeError("GStreamer process exited unexpectedly")

            if writer is not None and writer.stdin is not None:
                writer.stdin.write(annotated.tobytes())

            if SHOW_LOCAL_WINDOW:
                cv2.imshow(WINDOW_NAME, annotated)
                key = cv2.waitKey(1) & 0xFF
                if key == 27 or key in (ord('q'), ord('Q')):
                    break
                if key != 255:
                    print(f"[KEY] key={key} char={chr(key) if 32 <= key <= 126 else '?'}")
                    handle_keypress(key, selected_target, person_tracks, state)
            else:
                key = kb.get_key()
                if key == 27 or key in (ord('q'), ord('Q')):
                    break
                if key != 255:
                    print(f"[KEY] key={key} char={chr(key) if 32 <= key <= 126 else '?'}")
                    handle_keypress(key, selected_target, person_tracks, state)

# =========================================================
# PROGRAM ENTRY
# =========================================================
def main():
    print("Starting program...")
    cap = None
    writer = None
    ser = None
    rpi_ser = None

    try:
        cap, cam_w, cam_h = open_camera()
        if LIVE_TUNING and SHOW_LOCAL_WINDOW:
            setup_tuning_sliders()
        writer = None

        if ENABLE_GSTREAM_STREAM:
            writer = open_gstream_writer(cam_w, cam_h)
        model = load_model()
        cmd_sock = create_command_socket()
        ser = open_serial()
        rpi_ser = open_rpi_uart()
        if ser:
            t = threading.Thread(target=serial_worker, args=(ser,), daemon=True)
            t.start()
        if ser:
            ser.write(b"CENTER\n") # Ensure turret starts centered - visual confirmation of serial working
            time.sleep(0.5)  # Give the Nano a moment to process the initial command
        run_detection_loop(cap, model, writer, cmd_sock, ser, rpi_ser)

    except RuntimeError as err:
        print(f"ERROR: {err}")
    
    except KeyboardInterrupt:
        print("Interrupted by user")

    finally:
        if cap is not None:
            cap.release()

        if ser is not None:
            try:
                ser.write(b"LASER=0\n")
                time.sleep(0.1)
                ser.write(b"CENTER\n")
                time.sleep(0.5)
                ser.close()
            except Exception:
                pass

        if writer is not None:
            try:
                if writer.stdin:
                    writer.stdin.close()
            except Exception:
                pass

            try:
                writer.terminate()
                writer.wait(timeout=2)
            except Exception:
                pass
        if rpi_ser is not None:
            try:
                rpi_ser.close()
            except Exception:
                pass
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
