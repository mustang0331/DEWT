import cv2

from config import (
    TRACK_CLASS_NAME,
    USE_PERSON_MEMORY,
    MAX_FRAMES_LOST,
    REACQ_SEARCH_RADIUS,
)
from vision.reid import extract_person_embedding


def extract_person_tracks(result, model):
    """Extract person detections, largest box first"""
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


def _store_lock(state, item):
    x1, y1, x2, y2 = item["box"]
    state["last_locked_position"] = ((x1 + x2) // 2, (y1 + y2) // 2)
    state["locked_bbox_width"] = item.get("width", x2 - x1)
    state["locked_bbox_height"] = item.get("height", y2 - y1)
    if USE_PERSON_MEMORY:
        state["locked_embedding"] = extract_person_embedding(
            state.get("current_frame"), item["box"]
        )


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
                _store_lock(state, item)
                break

        # Locked target not visible: try to reacquire a nearby, similar person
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
                _store_lock(state, reacquired)
                print(f"[REACQUIRED] ID {reacquired['id']} at distance {best_distance:.1f}px")
    else:
        if state["target_index"] >= len(person_tracks):
            state["target_index"] = 0
        selected_target = person_tracks[state["target_index"]]

    return selected_target, locked_target_visible
