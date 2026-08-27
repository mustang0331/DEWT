from config import *
from state import create_state

from hardware.camera import open_camera
from hardware.nano_serial import (
    open_serial,
    serial_worker,
    read_serial_debug,
    update_nano_output,
)
from hardware.rpi_uart import open_rpi_uart, handle_rpi_uart
from vision.model import load_model, run_model
from vision.tracking import extract_person_tracks, select_target
from control.aim import compute_aim_command
from control.search import update_search_mode
from ui.overlay import draw_tracking_overlay
from ui.keyboard import TerminalKeyboard, handle_keypress

import cv2
import time
import threading


def run_detection_loop(cap, model, ser=None, rpi_ser=None):
    state = create_state()

    print("Controls: T=tracking | SPACE=lock | R=reticle | S=next | P=search | Q/ESC=quit")

    with TerminalKeyboard(True) as kb:
        while True:
            # ---- CAMERA ----
            ret, frame = cap.read()
            if not ret:
                print("Failed to read frame")
                break

            state["current_frame"] = frame

            # ---- MODEL ----
            results = run_model(model, frame, state)
            if results is None:
                continue

            result = results[0]

            # ---- TRACKING ----
            person_tracks = extract_person_tracks(result, model)
            selected_target, _ = select_target(person_tracks, state)

            # ---- SEARCH ----
            selected_target = update_search_mode(
                selected_target,
                person_tracks,
                state
            )

            # ---- RPI INPUT ----
            handle_rpi_uart(rpi_ser, selected_target, person_tracks, state)

            # ---- CONTROL ----
            compute_aim_command(selected_target, frame.shape, state)

            # ---- NANO OUTPUT ----
            update_nano_output(ser, selected_target, state)

            # ---- OVERLAY ----
            annotated = draw_tracking_overlay(frame, selected_target, state)

            # ---- SERIAL DEBUG ----
            read_serial_debug(ser)

            # ---- DISPLAY ----
            cv2.imshow(WINDOW_NAME, annotated)

            # ---- KEYBOARD ----
            # waitKey also pumps the OpenCV window; fall back to terminal keys
            key = cv2.waitKey(1) & 0xFF
            if key == 255:
                key = kb.get_key()

            if key == 27 or key in (ord('q'), ord('Q')):
                break

            if key != 255:
                handle_keypress(key, selected_target, person_tracks, state)

def main():
    print("Starting program...")

    cap = open_camera()
    model = load_model()
    ser = open_serial()
    rpi_ser = open_rpi_uart()

    if ser:
        t = threading.Thread(target=serial_worker, args=(ser,), daemon=True)
        t.start()
        ser.write(b"CENTER\n")
        time.sleep(0.5)

    try:
        run_detection_loop(cap, model, ser, rpi_ser)

    finally:
        if ser:
            ser.write(b"LASER=0\n")
            ser.write(b"CENTER\n")
            ser.close()

        if rpi_ser:
            rpi_ser.close()

        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()