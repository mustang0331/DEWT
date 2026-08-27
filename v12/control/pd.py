from config import JETSON_CURVE_POWER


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