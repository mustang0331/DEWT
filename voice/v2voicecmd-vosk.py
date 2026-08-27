import os
import socket
import time
import json
import queue
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import subprocess

# =========================================================
# CONFIGURATION
# =========================================================
TURRET_HOST = "127.0.0.1"
TURRET_PORT = 6001

PRINT_HEARD_TEXT = True

SIMON_MODE = True
SIMON_PREFIX = "simon says"

USE_WAKE_WORD = False
WAKE_WORDS = ["turret", "system"]

VOSK_MODEL_PATH = os.path.expanduser("~/vosk-model-small-en-us-0.15")
SAMPLE_RATE = 16000
CHANNELS = 1
COMMAND_COOLDOWN_SECONDS = 2.0
last_command = None
last_command_time = 0


audio_queue = queue.Queue()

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
# AUDIO CONFIRMATION
# =========================================================
def speak_confirmation(command: str):
    phrases = {
        "LOCK": "target lock toggled",
        "TRACK": "tracking toggled",
        "TRACK_ON": "tracking enabled",
        "TRACK_OFF": "tracking disabled",
        "NEXT": "next target",
        "RETICLE": "reticle switched",
    }

    phrase = phrases.get(command)
    if phrase is None:
        return

    subprocess.Popen(
        ["espeak", phrase],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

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
    global SIMON_MODE

    text = text.lower().strip()

    if text in ["exit", "quit", "stop voice", "shutdown voice"]:
        return "EXIT_PROGRAM"

    if text == "enable simon says":
        return "ENABLE_SIMON_MODE"

    if text == "disable simon says":
        return "DISABLE_SIMON_MODE"

    if USE_WAKE_WORD:
        if not has_wake_word(text):
            return None
        text = strip_wake_words(text)

    if SIMON_MODE:
        if not text.startswith(SIMON_PREFIX):
            return None

        text = text[len(SIMON_PREFIX):].strip()

        if not text:
            return None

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

    if any(phrase in text for phrase in [
        "tracking on",
        "enable tracking",
        "track on",
    ]):
        return "TRACK_ON"

    if any(phrase in text for phrase in [
        "tracking off",
        "disable tracking",
        "track off",
        "stop tracking",
    ]):
        return "TRACK_OFF"

    if any(phrase in text for phrase in [
        "toggle tracking",
        "tracking toggle",
    ]):
        return "TRACK"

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
# VOSK AUDIO
# =========================================================
def audio_callback(indata, frames, time_info, status):
    if status:
        print(f"[AUDIO] {status}")
    audio_queue.put(bytes(indata))



def should_send_command(command: str) -> bool:
    global last_command, last_command_time

    now = time.time()

    # Block same command repeated too quickly
    if command == last_command and (now - last_command_time) < COMMAND_COOLDOWN_SECONDS:
        print(f"[DEBOUNCE] Ignored repeat {command}")
        return False

    last_command = command
    last_command_time = now
    return True



# =========================================================
# MAIN LOOP
# =========================================================
def main():
    global SIMON_MODE

    print("Vosk voice command controller starting...")
    print(f"Sending commands to {TURRET_HOST}:{TURRET_PORT}")
    print(f"Simon Says mode: {'ON' if SIMON_MODE else 'OFF'}")
    print("Say commands like:")
    print("  simon says lock")
    print("  simon says next target")
    print("  simon says tracking")
    print("  simon says switch reticle")
    print()

    model = Model(VOSK_MODEL_PATH)
    recognizer = KaldiRecognizer(model, SAMPLE_RATE)

    with sd.RawInputStream(
        samplerate=SAMPLE_RATE,
        blocksize=8000,
        dtype="int16",
        channels=CHANNELS,
        callback=audio_callback
    ):
        print("[VOSK] Listening...\n")

        while True:
            data = audio_queue.get()

            if recognizer.AcceptWaveform(data):
                result = json.loads(recognizer.Result())
                text = result.get("text", "").lower().strip()

                if not text:
                    continue

                if PRINT_HEARD_TEXT:
                    print(f"[HEARD] {text}")

                command = parse_command(text)

                if command == "EXIT_PROGRAM":
                    print("Exit phrase detected. Stopping voice controller.")
                    break

                elif command == "ENABLE_SIMON_MODE":
                    SIMON_MODE = True
                    print("[MODE] Simon Says mode ON")

                elif command == "DISABLE_SIMON_MODE":
                    SIMON_MODE = False
                    print("[MODE] Simon Says mode OFF")

                elif command is not None:
                    if should_send_command(command):
                        send_turret_command(command)
                        speak_confirmation(command)

                else:
                    print("[IGNORED] No mapped command")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped by Ctrl+C")