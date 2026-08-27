import cv2

from config import (
    USB_CAMERA_INDEX,
    LAPTOP_CAMERA_INDEX,
    FRAME_WIDTH,
    FRAME_HEIGHT,
)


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

    actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"Camera ready. Actual resolution: {actual_w}x{actual_h}")

    return cap
