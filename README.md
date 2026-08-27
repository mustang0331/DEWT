# D.E.W.T.

**Directed Energy Weapon Turret** - a deliberately overblown name for a pan/tilt mount
with a laser pointer on it. Built for a GMU Embedded Systems course.

A Jetson runs YOLOv8 person detection and tracking, computes pan/tilt corrections, and
sends them over USB serial to an Arduino Nano ESP32 that drives the servos and the laser.
A Raspberry Pi provides physical buttons (kill, track, next, reticle, lock) and an
ultrasonic distance sensor over UART.

```
   Raspberry Pi  --UART 9600-->  Jetson  --USB serial 115200-->  Nano ESP32
   buttons + range              YOLOv8 + PD control              servos + laser
```

## Layout

| Folder | Contents |
|---|---|
| `v12/` | **Current application.** Modular refactor of the v11 script. Run on the Jetson. |
| `v11turret-rpi.py` | Last known-good single-file version — fallback until v12 is validated on hardware. Run from the repo root. |
| `firmware/` | Arduino sketches for the Nano ESP32. See the table below. |
| `models/` | BoT-SORT re-ID tracker config. YOLO weights are gitignored; ultralytics downloads them on first run. |
| `rpi/` | Raspberry Pi scripts — buttons and ultrasonic sensor over UART. |
| `voice/` | Voice-command experiments: v1 basic, v2 Vosk, v3 Whisper. Optional. |
| `docs/` | Board, network, and serial setup notes. |

### Firmware sketches

| Sketch | Protocol | Notes |
|---|---|---|
| `v7slew` | `CMD_X` | **Current.** Adds slew smoothing on top of v6. |
| `v6tune` | `CMD_X` | First sketch on the current protocol. |
| `v5xandy` | `ERR_X` | Older protocol — the Nano did the error-to-angle math. |
| `v4tuning-STABLE` | `ERR_X` | Last stable sketch of the `ERR_X` era. |
| `WORKINGTESTSCRIPT` | — | Servo sweep bring-up test, no serial protocol. |

## Setup

Full board, UART, camera, and GStreamer notes are in [docs/setup.md](docs/setup.md).

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt          # add -r requirements-voice.txt for voice/
```

## Running (on the Jetson)

```bash
cd v12
python3 main.py
```

Fallback, from the repo root:

```bash
python3 v11turret-rpi.py
```

The first run exports the YOLO model to a TensorRT `.engine` file — that takes a few
minutes and only happens once.

Controls: `T` tracking on/off · `SPACE` lock/unlock target · `S` next target ·
`R` reticle style · `P` search pattern · `Q`/`ESC` quit.

## Serial protocol

Jetson → Nano ESP32, 115200 baud, newline-terminated. Parsed in
[firmware/v7slew/v7slew.ino](firmware/v7slew/v7slew.ino).

```
CMD_X=<int>,CMD_Y=<int>   relative pan/tilt move in degrees, clamped to +/-15
LASER=1 / LASER=0         laser on/off
CENTER                    laser off, recenter servos
```

Raspberry Pi → Jetson, 9600 baud:

```
DIST_M=<float>   ultrasonic range
KILL=1  TRACK  NEXT  RETICLE  LOCK  SEARCH
```

## Deploying

```bash
scp -r * <user>@<jetson-host>:~/dewt/
```

## License

MIT — see [LICENSE](LICENSE).
