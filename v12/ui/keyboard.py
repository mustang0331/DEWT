import select
import sys
import termios
import tty

from config import USE_PERSON_MEMORY
from control.search import start_search_pattern
from vision.reid import extract_person_embedding


class TerminalKeyboard:
    def __init__(self, enabled=True):
        self.enabled = enabled and sys.stdin.isatty()
        self.old_settings = None

    def __enter__(self):
        if self.enabled:
            self.old_settings = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin.fileno())
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.enabled and self.old_settings is not None:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)

    def get_key(self):
        if not self.enabled:
            return 255

        dr, _, _ = select.select([sys.stdin], [], [], 0)
        if dr:
            ch = sys.stdin.read(1)
            if ch:
                return ord(ch)
        return 255


def _clear_lock(state):
    state["target_locked"] = False
    state["locked_id"] = None
    state["last_locked_position"] = None
    state["locked_embedding"] = None
    state["locked_bbox_width"] = None
    state["locked_bbox_height"] = None
    state["frames_lost"] = 0


def handle_keypress(key, selected_target, person_tracks, state):
    if key in (ord('t'), ord('T')):
        state["tracking_enabled"] = not state["tracking_enabled"]
        print(f"[HANDLE] Tracking -> {'ON' if state['tracking_enabled'] else 'OFF'}")

    elif key == 32:  # SPACE: lock/unlock current target
        if not state["target_locked"]:
            if selected_target is not None and selected_target["id"] is not None:
                state["target_locked"] = True
                state["locked_id"] = selected_target["id"]
                x1, y1, x2, y2 = selected_target["box"]
                state["last_locked_position"] = ((x1 + x2) // 2, (y1 + y2) // 2)
                state["locked_bbox_width"] = selected_target.get("width", x2 - x1)
                state["locked_bbox_height"] = selected_target.get("height", y2 - y1)
                state["frames_lost"] = 0
                if USE_PERSON_MEMORY:
                    state["locked_embedding"] = extract_person_embedding(
                        state.get("current_frame"), selected_target["box"]
                    )
        else:
            _clear_lock(state)

    elif key in (ord('r'), ord('R')):
        state["reticle_mode"] = (
            "chevron" if state["reticle_mode"] == "crosshair" else "crosshair"
        )

    elif key in (ord('s'), ord('S')):  # Next target (also drops any lock)
        _clear_lock(state)

        if len(person_tracks) > 0:
            state["target_index"] = (state["target_index"] + 1) % len(person_tracks)
            print(f"[HANDLE] NEXT target rank -> {state['target_index'] + 1}")
        else:
            print("[HANDLE] NEXT ignored: no targets")

    elif key in (ord('p'), ord('P')):  # Toggle search pattern
        if state.get("search_enabled", False):
            state["search_enabled"] = False
            state["search_old_locked_id"] = None
            print("[SEARCH] OFF")
        else:
            start_search_pattern(state)
