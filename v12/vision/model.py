import os

from ultralytics import YOLO

from config import (
    MODEL_PATH,
    IMG_SIZE,
    FRAME_SKIP,
    USE_TRACKING,
    USE_REID,
    TRACKER_REID_YAML,
)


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

    tracker_name = TRACKER_REID_YAML if USE_REID else "botsort.yaml"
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
