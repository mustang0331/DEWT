#!/usr/bin/python3
import RPi.GPIO as GPIO
import time
import serial

# UART to Jetson
ser = serial.Serial('/dev/serial0', 9600, timeout=1)

# BOARD pin numbering
TRIG_PIN = 16
ECHO_PIN = 18

KILL_BTN_PIN = 12
TRACK_BTN_PIN = 22
NEXT_BTN_PIN = 24
RETICLE_BTN_PIN = 26
LOCK_BTN_PIN = 32

SEND_RATE = 0.25  # seconds between distance sends


def setup():
    GPIO.setmode(GPIO.BOARD)

    GPIO.setup(TRIG_PIN, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(ECHO_PIN, GPIO.IN)

    GPIO.setup(KILL_BTN_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(TRACK_BTN_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(NEXT_BTN_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(RETICLE_BTN_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(LOCK_BTN_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)

    time.sleep(1)


def send(msg):
    ser.write((msg + "\n").encode("utf-8"))
    print("[TX]", msg)


def checkdist():
    GPIO.output(TRIG_PIN, GPIO.HIGH)
    time.sleep(0.000015)
    GPIO.output(TRIG_PIN, GPIO.LOW)

    timeout = time.time() + 0.03
    while not GPIO.input(ECHO_PIN):
        if time.time() > timeout:
            return None

    t1 = time.time()

    timeout = time.time() + 0.03
    while GPIO.input(ECHO_PIN):
        if time.time() > timeout:
            return None

    t2 = time.time()
    return (t2 - t1) * 340 / 2


def button_pressed(pin):
    return GPIO.input(pin) == GPIO.LOW


def loop():
    last_distance_send = 0
    last_buttons = {
        KILL_BTN_PIN: False,
        TRACK_BTN_PIN: False,
        NEXT_BTN_PIN: False,
        RETICLE_BTN_PIN: False,
        LOCK_BTN_PIN: False,
    }

    while True:
        now = time.time()

        # Send ultrasonic distance periodically
        if now - last_distance_send >= SEND_RATE:
            distance = checkdist()
            if distance is not None:
                send(f"DIST_M={distance:.2f}")
            else:
                send("DIST_M=ERR")
            last_distance_send = now

        # Edge-detect buttons so holding button does not spam commands
        buttons = {
            KILL_BTN_PIN: "KILL=1",
            TRACK_BTN_PIN: "TRACK",
            NEXT_BTN_PIN: "NEXT",
            RETICLE_BTN_PIN: "RETICLE",
            LOCK_BTN_PIN: "LOCK",
        }

        for pin, cmd in buttons.items():
            pressed = button_pressed(pin)

            if pressed and not last_buttons[pin]:
                send(cmd)

            last_buttons[pin] = pressed

        time.sleep(0.03)


def destroy():
    GPIO.cleanup()
    ser.close()


if __name__ == '__main__':
    setup()
    try:
        loop()
    finally:
        destroy()