import os

# Model/tracker files are looked up in this package folder, the parent prjpc
# folder, and prjpc/models, so they don't need to be copied into v12/.
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


def _find_file(name):
    for folder in (_HERE, _ROOT, os.path.join(_ROOT, "models")):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return path
    return name


# =========================================================
# CAMERA
# =========================================================
USB_CAMERA_INDEX = 1
LAPTOP_CAMERA_INDEX = 0
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720
WINDOW_NAME = "Target Center Extraction"

# =========================================================
# MODEL
# =========================================================
MODEL_PATH = _find_file("yolov8m.pt")   # (n,m,l,xl)  yolov8n = faster control loop
IMG_SIZE = 640
FRAME_SKIP = 1                  # Process every Nth frame (1 = no skip)

# =========================================================
# SERIAL: Jetson -> Nano ESP32
# =========================================================
ENABLE_SERIAL = True
SERIAL_PORT = "/dev/ttyACM0"    # preferred first, then auto-scan
SERIAL_BAUD = 115200

# =========================================================
# SERIAL: Jetson <-> Raspberry Pi UART
# =========================================================
ENABLE_RPI_UART = True
RPI_SERIAL_PORT = "/dev/ttyTHS1"   # may be /dev/ttyTHS0 or /dev/ttyS0
RPI_SERIAL_BAUD = 9600

# =========================================================
# TRACKING
# =========================================================
USE_TRACKING = True             # SORT tracking for persistent IDs
USE_REID = True                 # BoT-SORT tracker with re-identification
TRACKER_REID_YAML = _find_file("botsort_reid.yaml")
TRACK_CLASS_NAME = "person"
USE_PERSON_MEMORY = False       # Lightweight color-histogram re-identification
MAX_FRAMES_LOST = 90            # ~3 sec at 30fps before dropping a locked target
REACQ_SEARCH_RADIUS = 250       # px radius for reacquiring a lost target

# =========================================================
# UI
# =========================================================
RETICLE_DEFAULT = "crosshair"   # "crosshair" or "chevron"
SHOW_DEBUG_OVERLAY = False      # False = clean video
SHOW_HELP_OVERLAY = True        # Small bottom status text

# =========================================================
# DEADBAND around frame center
# =========================================================
DEADBAND_X = 40
DEADBAND_Y = 40
# Laser deadband is slightly larger to prevent jitter when near center
LASER_DEADBAND_X = int(DEADBAND_X * 1.5)
LASER_DEADBAND_Y = int(DEADBAND_Y * 1.5)

# =========================================================
# SEARCH PATTERN
# =========================================================
SEARCH_CMD_X = 4
SEARCH_CMD_Y = 0
SEARCH_SWITCH_TIME = 2.0
SEARCH_TILT_STEP_CMD = 3
SEARCH_TILT_STEP_TIME = SEARCH_SWITCH_TIME * 2
ENABLE_SEARCH_WHEN_NO_TARGET = True
MIN_LOST_TIME = 2.0             # seconds without a target before search/center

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


def clamp_pct(x):
    return max(0, min(100, int(x)))


def lerp_pct(low, high, pct):
    pct = clamp_pct(pct) / 100.0
    return low + (high - low) * pct


# Derived control values
JETSON_ALPHA = lerp_pct(0.08, 0.35, TWITCH_THROTTLE)
JETSON_CURVE_POWER = lerp_pct(2.6, 1.25, EDGE_AGGRESSION_THROTTLE)
JETSON_MAX_CMD_X = int(lerp_pct(3, 14, SPEED_THROTTLE))
JETSON_MAX_CMD_Y = int(lerp_pct(3, 14, SPEED_THROTTLE))
JETSON_HARD_STOP_X = int(lerp_pct(8, 32, STABILITY_THROTTLE))
JETSON_HARD_STOP_Y = int(lerp_pct(6, 24, STABILITY_THROTTLE))
SERIAL_SEND_RATE = lerp_pct(0.045, 0.010, COMMAND_RATE_THROTTLE)

# =========================================================
# PD CONTROLLER
# =========================================================
USE_PD_CONTROL = True

KP_X = 0.018     # PUSH X
KD_X = 0.12      # BRAKE X

KP_Y = 0.018
KD_Y = 0.12
