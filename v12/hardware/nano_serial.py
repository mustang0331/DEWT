import glob
import queue
import sys
import time

import serial

from config import (
    ENABLE_SERIAL,
    SERIAL_PORT,
    SERIAL_BAUD,
    SERIAL_SEND_RATE,
    ENABLE_SEARCH_WHEN_NO_TARGET,
    MIN_LOST_TIME,
    SEARCH_CMD_X,
    SEARCH_SWITCH_TIME,
    SEARCH_TILT_STEP_CMD,
    SEARCH_TILT_STEP_TIME,
)
from control.search import start_search_pattern

# Only keep the latest command to prevent backlog
serial_queue = queue.Queue(maxsize=1)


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


def serial_worker(ser):
    while True:
        msg = serial_queue.get()
        if msg is None:
            break  # Exit signal
        try:
            ser.write(msg.encode("utf-8"))
        except Exception as e:
            print(f"Serial worker error: {e}")


def send_serial_cmd(ser, cmd_x, cmd_y, state):
    if ser is None:
        return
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


def _set_laser(ser, state, on):
    if state.get("laser_on", False) == on:
        return
    try:
        ser.write(b"LASER=1\n" if on else b"LASER=0\n")
        print(f"[SERIAL OUT] LASER={1 if on else 0}")
        state["laser_on"] = on
    except Exception:
        pass


def update_nano_output(ser, selected_target, state):
    """Send the per-frame commands to the Nano: tracking commands and laser
    while a target is visible, otherwise search sweep / recenter."""
    if ser is None:
        return

    now = time.time()
    target_visible = state["tracking_enabled"] and selected_target is not None

    if target_visible:
        state["last_target_time"] = now
        state["sent_center"] = False

        send_serial_cmd(ser, state.get("cmd_x", 0), state.get("cmd_y", 0), state)
        _set_laser(ser, state, state.get("laser_on_target", False))
        return

    # ---- No target visible ----
    _set_laser(ser, state, False)

    # Auto-start search after target has been lost for MIN_LOST_TIME
    if ENABLE_SEARCH_WHEN_NO_TARGET and not state.get("search_enabled", False):
        if now - state["last_target_time"] > MIN_LOST_TIME:
            start_search_pattern(state)

    if ENABLE_SEARCH_WHEN_NO_TARGET and state.get("search_enabled", False):
        # Sweep left/right, stepping tilt every SEARCH_TILT_STEP_TIME
        if now - state.get("last_search_switch", 0) > SEARCH_SWITCH_TIME:
            state["search_dir"] *= -1
            state["last_search_switch"] = now

        tilt_cmd = 0
        if now - state.get("last_search_tilt_step", 0) > SEARCH_TILT_STEP_TIME:
            state["search_tilt_dir"] *= -1
            tilt_cmd = SEARCH_TILT_STEP_CMD * state["search_tilt_dir"]
            state["last_search_tilt_step"] = now
            print("[SEARCH] Tilt step")

        send_serial_cmd(ser, SEARCH_CMD_X * state["search_dir"], tilt_cmd, state)
        state["sent_center"] = False

    elif now - state["last_target_time"] > MIN_LOST_TIME:
        if not state.get("sent_center", False):
            try:
                ser.write(b"CENTER\n")
                print("[SERIAL OUT] CENTER")
                state["sent_center"] = True
            except Exception:
                pass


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
