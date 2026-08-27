import cv2

from config import (
    DEADBAND_X,
    DEADBAND_Y,
    LASER_DEADBAND_X,
    LASER_DEADBAND_Y,
    MAX_FRAMES_LOST,
    SHOW_DEBUG_OVERLAY,
    SHOW_HELP_OVERLAY,
    SPEED_THROTTLE,
    TWITCH_THROTTLE,
    EDGE_AGGRESSION_THROTTLE,
    STABILITY_THROTTLE,
    JETSON_ALPHA,
    JETSON_CURVE_POWER,
    JETSON_MAX_CMD_X,
)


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


def draw_tracking_overlay(annotated, selected_target, state):
    """Pure drawing: aim math already ran in control.aim and lives in state."""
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

        laser_on_target = state.get("laser_on_target", False)

        # Deadzone box
        cv2.rectangle(
            annotated,
            (fx - DEADBAND_X, fy - DEADBAND_Y),
            (fx + DEADBAND_X, fy + DEADBAND_Y),
            (255, 255, 0),
            1,
        )
        # Laser deadzone box
        cv2.rectangle(
            annotated,
            (fx - LASER_DEADBAND_X, fy - LASER_DEADBAND_Y),
            (fx + LASER_DEADBAND_X, fy + LASER_DEADBAND_Y),
            (0, 0, 255) if laser_on_target else (0, 255, 255),
            1,
        )

        if SHOW_DEBUG_OVERLAY:
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)

            cv2.putText(
                annotated,
                f"Target ID: {selected_target['id']}",
                (x1, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )

            size = 8
            cv2.line(annotated, (cx - size, cy - size), (cx + size, cy + size), (0, 0, 255), 2)
            cv2.line(annotated, (cx - size, cy + size), (cx + size, cy - size), (0, 0, 255), 2)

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
                f"alpha={JETSON_ALPHA:.2f} curve={JETSON_CURVE_POWER:.2f} maxCmd={JETSON_MAX_CMD_X}",
                (20, 115),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 255, 0),
                2,
            )
            cv2.line(annotated, (fx, fy), (fx + state.get("cmd_x", 0) * 10, fy), (255, 0, 0), 2)
            cv2.line(annotated, (fx, fy), (fx, fy + state.get("cmd_y", 0) * 10), (0, 255, 0), 2)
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

    if SHOW_HELP_OVERLAY:
        lock_text = (
            f"LOCKED ID={state['locked_id']}"
            if state["target_locked"] and state["locked_id"] is not None
            else "UNLOCKED"
        )

        cv2.putText(
            annotated,
            "T=tracking  SPACE=lock  R=reticle  S=next  P=search  Q/ESC=quit",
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
