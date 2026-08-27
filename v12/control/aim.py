from config import (
    DEADBAND_X,
    DEADBAND_Y,
    LASER_DEADBAND_X,
    LASER_DEADBAND_Y,
    JETSON_ALPHA,
    JETSON_HARD_STOP_X,
    JETSON_HARD_STOP_Y,
    JETSON_MAX_CMD_X,
    JETSON_MAX_CMD_Y,
    USE_PD_CONTROL,
    KP_X,
    KD_X,
    KP_Y,
    KD_Y,
)
from control.pd import pd_command, curved_error


def compute_aim_command(selected_target, frame_shape, state):
    """Turn the target's offset from frame center into servo commands.

    Stores results in state: cmd_x, cmd_y, laser_on_target, last_error_x/y.
    Does nothing when tracking is off or there is no target (the serial
    layer only sends commands when a target is visible).
    """
    if not state["tracking_enabled"] or selected_target is None:
        state["laser_on_target"] = False
        return

    h, w = frame_shape[:2]
    fx = w // 2
    fy = h // 2

    x1, y1, x2, y2 = selected_target["box"]
    cx = (x1 + x2) // 2
    cy = (y1 + y2) // 2

    error_x = cx - fx
    error_y = cy - fy

    # Exponential smoothing: lower alpha = smoother, higher = more responsive
    alpha = JETSON_ALPHA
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
        cmd_x = pd_command(smooth_error_x, "x", state, DEADBAND_X, JETSON_MAX_CMD_X, KP_X, KD_X)
        cmd_y = pd_command(smooth_error_y, "y", state, DEADBAND_Y, JETSON_MAX_CMD_Y, KP_Y, KD_Y)
    else:
        cmd_x = curved_error(smooth_error_x, DEADBAND_X, w // 2, JETSON_MAX_CMD_X)
        cmd_y = curved_error(smooth_error_y, DEADBAND_Y, h // 2, JETSON_MAX_CMD_Y)

    state["cmd_x"] = int(cmd_x)
    state["cmd_y"] = int(cmd_y)

    # Laser only fires when the raw error is inside the laser deadband
    state["laser_on_target"] = (
        abs(error_x) <= LASER_DEADBAND_X and
        abs(error_y) <= LASER_DEADBAND_Y
    )

    state["prev_error_x"] = error_x
    state["prev_error_y"] = error_y
    state["last_error_x"] = error_x
    state["last_error_y"] = error_y
