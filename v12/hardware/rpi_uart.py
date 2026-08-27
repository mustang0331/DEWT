import time

import serial

from config import ENABLE_RPI_UART, RPI_SERIAL_PORT, RPI_SERIAL_BAUD
from ui.keyboard import handle_keypress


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