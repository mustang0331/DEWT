#include <ESP32Servo.h>

// D5 = tilt servo
// D6 = pan servo
// D7 = laser

#define TILT_PIN  D5
#define PAN_PIN   D6
#define LASER_PIN D7

Servo tiltServo;
Servo panServo;

const bool DEBUG_SERIAL = true;

// Start positions
int panDeg  = 90;
int tiltDeg = 90;

// Safe angle limits
const int PAN_MIN_DEG  = 0;
const int PAN_MAX_DEG  = 180;
const int TILT_MIN_DEG = 20;
const int TILT_MAX_DEG = 160;

// Flip signs if direction is backwards
const int PAN_ERR_SIGN  = -1;
const int TILT_ERR_SIGN = 1;

// Tuning
const float PAN_GAIN  = 0.20;
const float TILT_GAIN = 0.15;

String inputLine = "";

void setLaser(bool on) {
  digitalWrite(LASER_PIN, on ? HIGH : LOW);
}

void moveFromError(int errX, int errY) {
  panDeg  += PAN_ERR_SIGN  * errX * PAN_GAIN;
  tiltDeg += TILT_ERR_SIGN * errY * TILT_GAIN;

  panDeg  = constrain(panDeg, PAN_MIN_DEG, PAN_MAX_DEG);
  tiltDeg = constrain(tiltDeg, TILT_MIN_DEG, TILT_MAX_DEG);

  // Update BOTH axes together
  panServo.write(panDeg);
  tiltServo.write(tiltDeg);

  if (DEBUG_SERIAL) {
    Serial.print("[MOVE] errX=");
    Serial.print(errX);
    Serial.print(" errY=");
    Serial.print(errY);
    Serial.print(" panDeg=");
    Serial.print(panDeg);
    Serial.print(" tiltDeg=");
    Serial.println(tiltDeg);
  }
}

void centerTurret() {
  panDeg = 90;
  tiltDeg = 90;

  panServo.write(panDeg);
  tiltServo.write(tiltDeg);

  if (DEBUG_SERIAL) {
    Serial.println("[CENTER]");
  }
}

void handleLine(String line) {
  line.trim();
  if (line.length() == 0) return;

  if (DEBUG_SERIAL) {
    Serial.print("RX: ");
    Serial.println(line);
  }

  if (line == "LASER=1") {
    setLaser(true);
    return;
  }

  if (line == "LASER=0") {
    setLaser(false);
    return;
  }

  if (line == "CENTER") {
    setLaser(false);
    centerTurret();
    return;
  }

  int exPos = line.indexOf("ERR_X=");
  int eyPos = line.indexOf("ERR_Y=");
  int commaPos = line.indexOf(',');

  if (exPos >= 0 && eyPos >= 0 && commaPos > exPos) {
    int errX = line.substring(exPos + 6, commaPos).toInt();
    int errY = line.substring(eyPos + 6).toInt();

    moveFromError(errX, errY);
  }
}

void pollSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();

    if (c == '\n') {
      handleLine(inputLine);
      inputLine = "";
    } else if (c != '\r') {
      inputLine += c;

      if (inputLine.length() > 120) {
        inputLine = "";
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);

  pinMode(LASER_PIN, OUTPUT);
  setLaser(false);

  tiltServo.attach(TILT_PIN);
  panServo.attach(PAN_PIN);

  centerTurret();

  if (DEBUG_SERIAL) {
    Serial.println("Turret controller ready - angle write mode");
  }
}

void loop() {
  pollSerial();
}
