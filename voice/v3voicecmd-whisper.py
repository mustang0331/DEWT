import socket
import time
import json
import queue
import sounddevice as sd
import subprocess
from faster_whisper import WhisperModel
import sounddevice as sd
import numpy as np

# =========================================================
# CONFIGURATION
# =========================================================
TURRET_HOST = "127.0.0.1"
TURRET_PORT = 6001

PRINT_HEARD_TEXT = True

SIMON_MODE = False
SIMON_PREFIX = "simon says"

USE_WAKE_WORD = False
WAKE_WORDS = ["turret", "system"]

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




def record_audio(seconds=2):
    audio = sd.rec(int(seconds * 16000), samplerate=16000, channels=1, dtype='float32')
    sd.wait()
    return audio.flatten()
# =========================================================
# AUDIO CONFIRMATION
# =========================================================
def speak_confirmation(command: str):
    phrases = {
        "LOCK": "target lock toggled",
        "TRACK": "tracking toggled",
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
        "tracking",
        "track",
        "tracking on",
        "tracking off",
        "enable tracking",
        "disable tracking",
        "track on",
        "track off",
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

    print("Whisper voice command controller starting...")
    print(f"Sending commands to {TURRET_HOST}:{TURRET_PORT}")
    print(f"Simon Says mode: {'ON' if SIMON_MODE else 'OFF'}\n")

    model = WhisperModel("base", device="cuda", compute_type="float16")

    while True:
        # Record 1.2 seconds
        audio = record_audio(1.2)

        # Transcribe
        segments, _ = model.transcribe(
            audio, 
            beam_size=1,
            vad_filter=True,
            language = "en"
        )

        for segment in segments:
            text = segment.text.lower().strip()
            if len(text) < 4:
                continue

            if not text:
                continue

            print(f"[HEARD] {text}")

            command = parse_command(text)

            if command == "EXIT_PROGRAM":
                print("Exit detected")
                return

            elif command == "ENABLE_SIMON_MODE":
                SIMON_MODE = True
                print("[MODE] Simon ON")

            elif command == "DISABLE_SIMON_MODE":
                SIMON_MODE = False
                print("[MODE] Simon OFF")

            elif command is not None:
                if should_send_command(command):
                    send_turret_command(command)
                    speak_confirmation(command)

            else:
                print("[IGNORED]")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped by Ctrl+C")