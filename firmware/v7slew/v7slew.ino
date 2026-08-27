//Servo Control. Used https://newbiely.com/tutorials/arduino-nano-esp32/arduino-nano-esp32-servo-motor
// as a reference for ESP32Servo library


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
//SLEW
int targetPanDeg = 90;
int targetTiltDeg = 90;

float smoothPan = 90;
float smoothTilt = 90;

float SERVO_SMOOTH = 0.2;  // 0.1 = smooth, 0.3 = faster
// Servo positions in degrees
int panDeg  = 90;
int tiltDeg = 90;

// Safe limits
const int PAN_CENTER_DEG  = 90;
const int TILT_CENTER_DEG = 105;

const int PAN_MIN_DEG  = 45;
const int PAN_MAX_DEG  = 180;

const int TILT_MIN_DEG = 70;
const int TILT_MAX_DEG = 160;

// Flip signs here if direction is backwards
const int PAN_SIGN  = -1;
const int TILT_SIGN = 1;

// Safety clamp only
const int MAX_CMD_STEP = 15;

String inputLine = "";

void setLaser(bool on) {
  digitalWrite(LASER_PIN, on ? HIGH : LOW);
}

int clampStep(int value) {
  return constrain(value, -MAX_CMD_STEP, MAX_CMD_STEP);
}

void writeServos() {
  targetPanDeg  = constrain(targetPanDeg, PAN_MIN_DEG, PAN_MAX_DEG);
  targetTiltDeg = constrain(targetTiltDeg, TILT_MIN_DEG, TILT_MAX_DEG);

  smoothPan  += (targetPanDeg - smoothPan) * SERVO_SMOOTH;
  smoothTilt += (targetTiltDeg - smoothTilt) * SERVO_SMOOTH;

  panServo.write((int)smoothPan);
  tiltServo.write((int)smoothTilt);
}

void centerTurret() {
  panDeg = PAN_CENTER_DEG;
  tiltDeg = TILT_CENTER_DEG;

  targetPanDeg = PAN_CENTER_DEG;
  targetTiltDeg = TILT_CENTER_DEG;

  smoothPan = PAN_CENTER_DEG;
  smoothTilt = TILT_CENTER_DEG;

  writeServos();

  if (DEBUG_SERIAL) {
    Serial.println("[CENTER]");
  }
}

void applyCommand(int cmdX, int cmdY) {
  cmdX = clampStep(cmdX);
  cmdY = clampStep(cmdY);

  targetPanDeg  += PAN_SIGN  * cmdX;
  targetTiltDeg += TILT_SIGN * cmdY;

  

  if (DEBUG_SERIAL) {
    Serial.print("[MOVE] cmdX=");
    Serial.print(cmdX);
    Serial.print(" cmdY=");
    Serial.print(cmdY);
    Serial.print(" targetPan=");
    Serial.print(targetPanDeg);
    Serial.print(" targetTilt=");
    Serial.print(targetTiltDeg);
    Serial.print(" smoothPan=");
    Serial.print(smoothPan);
    Serial.print(" smoothTilt=");
    Serial.println(smoothTilt);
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

  int cxPos = line.indexOf("CMD_X=");
  int cyPos = line.indexOf("CMD_Y=");
  int commaPos = line.indexOf(',');

  if (cxPos >= 0 && cyPos >= 0 && commaPos > cxPos) {
    int cmdX = line.substring(cxPos + 6, commaPos).toInt();
    int cmdY = line.substring(cyPos + 6).toInt();

    applyCommand(cmdX, cmdY);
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
    Serial.println("Nano turret actuator ready - CMD_X/CMD_Y angle mode");
  }
  Serial.println("new2");
}

void loop() {
  pollSerial();
  writeServos();
}
