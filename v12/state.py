import time
from config import RETICLE_DEFAULT

def create_state():
    return {
        "tracking_enabled": True,
        "target_locked": False,
        "locked_id": None,
        "reticle_mode": RETICLE_DEFAULT,
        "target_index": 0,

        "last_error_x": 0,
        "last_error_y": 0,
        "frame_count": 0,
        "last_results": None,

        "frames_lost": 0,
        "last_locked_position": None,
        "locked_embedding": None,
        "locked_bbox_width": None,
        "locked_bbox_height": None,

        "current_frame": None,

        "last_serial_send": 0,
        "sent_center": False,
        "laser_on": False,
        "laser_on_target": False,
        "last_target_time": time.time(),

        "rpi_distance_m": None,
        "kill_active": False,

        "search_enabled": False,
        "search_dir": 1,
        "last_search_switch": time.time(),
        "last_search_tilt_step": time.time(),
        "search_old_locked_id": None,
        "last_cmd_x_sent": 0,
        "search_confirm_frames": 0,
        "search_tilt_dir": 1,
    }