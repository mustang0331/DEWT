#Raspberry Pi Code for Ultrasonic Sensor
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

SEND_RATE = 2.0  # seconds between distance sends

#Setup for UART and Button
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


# Send distance (rounded to 2 decimals)
def send_distance(value):
    ser.write((f"{value:.2f}\n").encode("utf-8"))


# Send button commands - didnt use
def send_command(msg):
    ser.write((msg + "\n").encode("utf-8"))
    print("[TX]", msg)

#checks and calculate the distance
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

#Used as the kill switch - didnt implement
def button_pressed(pin):
    return GPIO.input(pin) == GPIO.LOW

#Used to initilaize distance, send distance, intialize button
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

        # Send ultrasonic distance
        if now - last_distance_send >= SEND_RATE:
            distance = checkdist()

            if distance is not None:
                send_distance(distance)

            last_distance_send = now

        #Used for not spamming command on button - not used in project
        buttons = {
            KILL_BTN_PIN: "KILL=1",
            TRACK_BTN_PIN: "TRACK",
            NEXT_BTN_PIN: "NEXT",
            RETICLE_BTN_PIN: "RETICLE",
            LOCK_BTN_PIN: "LOCK",
        }
        #sent button command to Jetson and used to kill of the program.        
        for pin, cmd in buttons.items():
            pressed = button_pressed(pin)

            if pressed and not last_buttons[pin]:
                send_command(cmd)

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