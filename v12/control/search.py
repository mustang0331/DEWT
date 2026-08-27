import time


def start_search_pattern(state):
    old_id = state.get("locked_id")

    state["search_enabled"] = True
    state["search_old_locked_id"] = old_id

    state["target_locked"] = False
    state["locked_id"] = None
    state["last_locked_position"] = None
    state["locked_embedding"] = None
    state["locked_bbox_width"] = None
    state["locked_bbox_height"] = None
    state["frames_lost"] = 0

    last_x = state.get("last_cmd_x_sent", 0)

    # If turret was last moving/looking right, search left first.
    # If it was moving/looking left, search right first.
    if last_x > 0:
        state["search_dir"] = -1
    elif last_x < 0:
        state["search_dir"] = 1
    else:
        state["search_dir"] = -1

    state["last_search_switch"] = time.time()
    state["last_search_tilt_step"] = time.time()

    print(f"[SEARCH] ON | ignoring old target ID={old_id} | first dir={state['search_dir']}")


def update_search_mode(selected_target, person_tracks, state):
    """While search mode is on, ignore the old target and only lock onto a
    NEW person seen for more than 3 consecutive frames. Returns the
    (possibly overridden) selected target."""
    if not state.get("search_enabled", False):
        return selected_target

    old_id = state.get("search_old_locked_id")

    new_candidates = [
        p for p in person_tracks
        if p.get("id") is not None and p.get("id") != old_id
    ]

    if len(new_candidates) > 0:
        state["search_confirm_frames"] += 1
        selected_target = None

        if state["search_confirm_frames"] > 3:
            selected_target = new_candidates[0]
            state["target_index"] = next(
                i for i, p in enumerate(person_tracks) if p is selected_target
            )
            state["search_enabled"] = False
            state["search_old_locked_id"] = None
            state["search_confirm_frames"] = 0
            print("[SEARCH] New target found. Tracking unlocked.")
    else:
        state["search_confirm_frames"] = 0
        selected_target = None

    return selected_target
