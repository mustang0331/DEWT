import ctypes
from ctypes import c_char_p, c_int, CFUNCTYPE

# Suppress ALSA warnings/spam
ERROR_HANDLER_FUNC = CFUNCTYPE(
    None, c_char_p, c_int, c_char_p, c_int, c_char_p
)

def py_error_handler(filename, line, function, err, fmt):
    pass

c_error_handler = ERROR_HANDLER_FUNC(py_error_handler)

try:
    asound = ctypes.cdll.LoadLibrary("libasound.so")
    asound.snd_lib_error_set_handler(c_error_handler)
except Exception:
    pass

import socket
import time
import speech_recognition as sr

# =========================================================
# CONFIGURATION
# =========================================================
TURRET_HOST = "127.0.0.1"
TURRET_PORT = 6001

AMBIENT_CALIBRATION_SECONDS = 2.0
PHRASE_TIME_LIMIT = 8
LISTEN_TIMEOUT = None   # None = wait indefinitely for speech

PRINT_HEARD_TEXT = True

SIMON_MODE = True
SIMON_PREFIX = "simon says"

# Optional wake word feature
USE_WAKE_WORD = False
WAKE_WORDS = ["turret", "system"]

# Microphone index for Logitech C270 from your device list
MIC_DEVICE_INDEX = 0

# =========================================================
# UDP SEND
# =========================================================
def send_turret_command(command: str):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.sendto(command.encode("utf-8"), (TURRET_HOST, TURRET_PORT))
        print(f"[SENT] {command}")
    finally:
        sock.close()


# =========================================================
# COMMAND PARSING
# =========================================================
def has_wake_word(text: str) -> bool:
    return any(word in text for word in WAKE_WORDS)


def strip_wake_words(text: str) -> str:
    cleaned = text
    for word in WAKE_WORDS:
        cleaned = cleaned.replace(word, "")
    return " ".join(cleaned.split())


def parse_command(text: str):
    text = text.lower().strip()

    # Voice script control
    if text in ["exit", "quit", "stop voice", "shutdown voice"]:
        return "EXIT_PROGRAM"

    if text == "enable simon says":
        return "ENABLE_SIMON_MODE"

    if text == "disable simon says":
        return "DISABLE_SIMON_MODE"

    # Optional wake word gate
    if USE_WAKE_WORD:
        if not has_wake_word(text):
            return None
        text = strip_wake_words(text)

    # Enforce Simon Says prefix
    if SIMON_MODE:
        if not text.startswith(SIMON_PREFIX):
            return None
        text = text[len(SIMON_PREFIX):].strip()

        # User only said "simon says"
        if not text:
            return None

    # LOCK
    if any(phrase in text for phrase in [
        "lock target",
        "target lock",
        "lock on",
        "toggle lock",
        "unlock target",
        "unlock",
        "lock",
        "online",
    ]):
        return "LOCK"

    # TRACK
    if any(phrase in text for phrase in [
        "toggle tracking",
        "tracking toggle",
        "tracking on",
        "tracking off",
        "enable tracking",
        "disable tracking",
        "track on",
        "track off",
        "track",
        "tracking",
    ]):
        return "TRACK"

    # NEXT  (put this BEFORE reticle)
    if any(phrase in text for phrase in [
        "next target",
        "switch target",
        "change target",
        "target next",
        "next person",
        "switch person",
        "next",
    ]):
        return "NEXT"

    # RETICLE
    if any(phrase in text for phrase in [
        "change reticle",
        "switch reticle",
        "toggle reticle",
        "reticle",
        "crosshair",
        "retic",
        "radical",
        "rhett",
    ]):
        return "RETICLE"

    return None


# =========================================================
# MAIN LOOP
# =========================================================
def main():
    global SIMON_MODE

    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = True
    recognizer.energy_threshold = 200
    recognizer.pause_threshold = 1.2
    recognizer.non_speaking_duration = 0.5
    recognizer.phrase_threshold = 0.2

    print("Voice command controller starting...")
    print(f"Sending commands to {TURRET_HOST}:{TURRET_PORT}")

    try:
        mic_names = sr.Microphone.list_microphone_names()
        print("\nAvailable microphones:")
        for i, name in enumerate(mic_names):
            print(f"  [{i}] {name}")
    except Exception as e:
        print(f"Could not list microphones: {e}")

    try:
        with sr.Microphone(device_index=MIC_DEVICE_INDEX) as source:
            print(f"\nUsing microphone index {MIC_DEVICE_INDEX}")
            print("Calibrating for ambient noise...")
            recognizer.adjust_for_ambient_noise(
                source,
                duration=AMBIENT_CALIBRATION_SECONDS
            )
            print("Calibration complete.")
            print("Listening for commands...\n")

            while True:
                try:
                    audio = recognizer.listen(
                        source,
                        timeout=LISTEN_TIMEOUT,
                        phrase_time_limit=PHRASE_TIME_LIMIT
                    )
                except sr.WaitTimeoutError:
                    continue

                try:
                    print("[INFO] processing audio...")
                    text = recognizer.recognize_google(audio)
                    normalized = text.lower().strip()

                    if PRINT_HEARD_TEXT:
                        print(f"[HEARD] {normalized}")

                    command = parse_command(normalized)

                    if command == "EXIT_PROGRAM":
                        print("Exit phrase detected. Stopping voice controller.")
                        break

                    elif command == "ENABLE_SIMON_MODE":
                        SIMON_MODE = True
                        print("[MODE] Simon Says mode ON")
                        continue

                    elif command == "DISABLE_SIMON_MODE":
                        SIMON_MODE = False
                        print("[MODE] Simon Says mode OFF")
                        continue

                    elif command is not None:
                        send_turret_command(command)

                    else:
                        print("[IGNORED] No mapped command")

                except sr.UnknownValueError:
                    print("[INFO] Could not understand audio")

                except sr.RequestError as e:
                    print(f"[ERROR] Speech recognition service failed: {e}")
                    time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopped by Ctrl+C")


if __name__ == "__main__":
    main()