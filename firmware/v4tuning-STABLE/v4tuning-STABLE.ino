// ===== Nano ESP32 Turret Controller - Tunable Velocity Mode =====
// D5 = tilt servo
// D6 = pan servo
// D7 = laser
//
// Expected serial input from Jetson:
//   ERR_X=123,ERR_Y=-45
//   CENTER
//   LASER=1
//   LASER=0
//   PRINT


const bool DEBUG_SERIAL = true;

const int tiltPin  = D5;
const int panPin   = D6;
const int laserPin = D7;

// =====================================================
// TUNING THROTTLES: 0 to 100 percent
// =====================================================
// SPEED_THROTTLE: overall motion speed. Higher = faster tracking.
// TWITCH_THROTTLE: reaction to small command changes. Higher = snappier, more jitter risk.
// OVERSHOOT_BRAKE_THROTTLE: damping/braking. Higher = less overshoot, more stable.
// SLEW_THROTTLE: how fast servo pulse can chase target. Higher = crisper response.
// DEADBAND_THROTTLE: ignores tiny Jetson commands. Higher = calmer center hold.
// COAST_THROTTLE: keeps moving between Jetson commands. Higher = smoother/continuous, more overshoot risk.
//
// Current recommended baseline: about 10 percent more aggressive than the stable setup.
const int SPEED_THROTTLE           = 70;
const int TWITCH_THROTTLE          = 60;
const int OVERSHOOT_BRAKE_THROTTLE = 45;
const int SLEW_THROTTLE            = 70;
const int DEADBAND_THROTTLE        = 20;
const int COAST_THROTTLE           = 60;

// =====================================================
// Measured safe servo limits
// =====================================================
const int TILT_UP      = 1000;
const int TILT_CENTER  = 1580;
const int TILT_DOWN    = 2000;

const int PAN_RIGHT    = 500;
const int PAN_CENTER   = 1390;
const int PAN_LEFT     = 2300;

// Safety limits
const int TILT_MIN_SAFE = TILT_UP;
const int TILT_MAX_SAFE = TILT_DOWN;
const int PAN_MIN_SAFE  = PAN_RIGHT;
const int PAN_MAX_SAFE  = PAN_LEFT;

// Flip signs if axis moves wrong way
const int PAN_ERR_SIGN  = -1;
const int TILT_ERR_SIGN = 1;

// =====================================================
// Derived tuning values
// =====================================================
int clampInt(int value, int minVal, int maxVal) {
  if (value < minVal) return minVal;
  if (value > maxVal) return maxVal;
  return value;
}

float clampFloat(float value, float minVal, float maxVal) {
  if (value < minVal) return minVal;
  if (value > maxVal) return maxVal;
  return value;
}

int clampPct(int value) {
  return clampInt(value, 0, 100);
}

float lerpPct(float low, float high, int pct) {
  float t = clampPct(pct) / 100.0f;
  return low + (high - low) * t;
}

// Higher deadband = less center twitch.
const int ERR_DEADBAND_X = (int)lerpPct(3, 18, DEADBAND_THROTTLE);
const int ERR_DEADBAND_Y = (int)lerpPct(3, 15, DEADBAND_THROTTLE);

// Gain converts Jetson command into Nano velocity.
const float PAN_GAIN  = lerpPct(0.45f, 1.35f, SPEED_THROTTLE);
const float TILT_GAIN = lerpPct(0.35f, 1.05f, SPEED_THROTTLE);

// Max velocity per servo frame.
const float MAX_STEP_PAN  = lerpPct(8.0f, 32.0f, TWITCH_THROTTLE);
const float MAX_STEP_TILT = lerpPct(6.0f, 24.0f, TWITCH_THROTTLE);

// How fast actual pulse catches target pulse.
const int SERVO_SLEW_STEP_PAN  = (int)lerpPct(18, 70, SLEW_THROTTLE);
const int SERVO_SLEW_STEP_TILT = (int)lerpPct(14, 55, SLEW_THROTTLE);

// Damping factor: lower = stronger brake, higher = more coast.
const float DAMPING_FACTOR = lerpPct(0.42f, 0.82f, 100 - OVERSHOOT_BRAKE_THROTTLE);

// How long Nano keeps last velocity if Jetson command pauses.
const unsigned long COMMAND_TIMEOUT_MS = (unsigned long)lerpPct(45, 180, COAST_THROTTLE);

// =====================================================
// State
// =====================================================
int currentTilt = TILT_CENTER;
int currentPan  = PAN_CENTER;

float targetTilt = TILT_CENTER;
float targetPan  = PAN_CENTER;

float velocityPan = 0;
float velocityTilt = 0;
unsigned long lastCommandMs = 0;

bool laserOn = false;
String inputLine = "";

// =====================================================
// Helpers
// =====================================================
void debugPrintState() {
  if (!DEBUG_SERIAL) return;

  Serial.print("[STATE] pan=");
  Serial.print(currentPan);
  Serial.print(" targetPan=");
  Serial.print(targetPan);
  Serial.print(" velPan=");
  Serial.print(velocityPan);
  Serial.print(" tilt=");
  Serial.print(currentTilt);
  Serial.print(" targetTilt=");
  Serial.print(targetTilt);
  Serial.print(" velTilt=");
  Serial.print(velocityTilt);
  Serial.print(" laser=");
  Serial.println(laserOn ? "ON" : "OFF");
}

void setLaser(bool on) {
  laserOn = on;
  digitalWrite(laserPin, laserOn ? HIGH : LOW);

  if (DEBUG_SERIAL) {
    Serial.print("[LASER] ");
    Serial.println(laserOn ? "ON" : "OFF");
  }
}

void centerTurret() {
  velocityPan = 0;
  velocityTilt = 0;

  targetTilt = clampFloat(TILT_CENTER, TILT_MIN_SAFE, TILT_MAX_SAFE);
  targetPan  = clampFloat(PAN_CENTER, PAN_MIN_SAFE, PAN_MAX_SAFE);

  currentTilt = (int)targetTilt;
  currentPan  = (int)targetPan;

  if (DEBUG_SERIAL) {
    Serial.println("[CMD] CENTER");
    debugPrintState();
  }
}

// =====================================================
// Servo pulse output - one 20 ms frame to both servos
// =====================================================
void outputServoFrame(int tiltPulse, int panPulse) {
  tiltPulse = clampInt(tiltPulse, TILT_MIN_SAFE, TILT_MAX_SAFE);
  panPulse  = clampInt(panPulse, PAN_MIN_SAFE, PAN_MAX_SAFE);

  digitalWrite(tiltPin, HIGH);
  digitalWrite(panPin, HIGH);

  if (tiltPulse <= panPulse) {
    delayMicroseconds(tiltPulse);
    digitalWrite(tiltPin, LOW);

    delayMicroseconds(panPulse - tiltPulse);
    digitalWrite(panPin, LOW);
  } else {
    delayMicroseconds(panPulse);
    digitalWrite(panPin, LOW);

    delayMicroseconds(tiltPulse - panPulse);
    digitalWrite(tiltPin, LOW);
  }

  int longestPulse = (tiltPulse > panPulse) ? tiltPulse : panPulse;
  delayMicroseconds(20000 - longestPulse);
}

// =====================================================
// Tracking update from Jetson
// =====================================================
void applyTrackingError(int errX, int errY) {
  if (abs(errX) <= ERR_DEADBAND_X) {
    velocityPan = 0;
  } else {
    velocityPan = clampFloat(PAN_GAIN * errX, -MAX_STEP_PAN, MAX_STEP_PAN);
  }

  if (abs(errY) <= ERR_DEADBAND_Y) {
    velocityTilt = 0;
  } else {
    velocityTilt = clampFloat(TILT_GAIN * errY, -MAX_STEP_TILT, MAX_STEP_TILT);
  }

  lastCommandMs = millis();

  if (DEBUG_SERIAL) {
    Serial.print("[TRACK] errX=");
    Serial.print(errX);
    Serial.print(" errY=");
    Serial.print(errY);
    Serial.print(" velPan=");
    Serial.print(velocityPan);
    Serial.print(" velTilt=");
    Serial.println(velocityTilt);
  }
}

// =====================================================
// Continuous velocity + damping + slew control
// =====================================================
void updateServoSlew() {
  unsigned long now = millis();

  if (now - lastCommandMs > COMMAND_TIMEOUT_MS) {
    velocityPan = 0;
    velocityTilt = 0;
  }

  // Damping: kills overshoot and prevents endless whipping.
  velocityPan  *= DAMPING_FACTOR;
  velocityTilt *= DAMPING_FACTOR;

  // Apply velocity every servo frame, even between Jetson messages.
  targetPan  += PAN_ERR_SIGN * velocityPan;
  targetTilt += TILT_ERR_SIGN * velocityTilt;

  targetPan  = clampFloat(targetPan, PAN_MIN_SAFE, PAN_MAX_SAFE);
  targetTilt = clampFloat(targetTilt, TILT_MIN_SAFE, TILT_MAX_SAFE);

  int targetPanInt = (int)(targetPan + 0.5f);
  int targetTiltInt = (int)(targetTilt + 0.5f);

  if (currentPan < targetPanInt) {
    currentPan += min(SERVO_SLEW_STEP_PAN, targetPanInt - currentPan);
  } else if (currentPan > targetPanInt) {
    currentPan -= min(SERVO_SLEW_STEP_PAN, currentPan - targetPanInt);
  }

  if (currentTilt < targetTiltInt) {
    currentTilt += min(SERVO_SLEW_STEP_TILT, targetTiltInt - currentTilt);
  } else if (currentTilt > targetTiltInt) {
    currentTilt -= min(SERVO_SLEW_STEP_TILT, currentTilt - targetTiltInt);
  }

  currentPan  = clampInt(currentPan, PAN_MIN_SAFE, PAN_MAX_SAFE);
  currentTilt = clampInt(currentTilt, TILT_MIN_SAFE, TILT_MAX_SAFE);
}

// =====================================================
// Serial handling
// =====================================================
void handleLine(String line) {
  line.trim();
  if (line.length() == 0) return;

  if (line == "CENTER") {
    centerTurret();
    return;
  }

  if (line == "LASER=1") {
    setLaser(true);
    return;
  }

  if (line == "LASER=0") {
    setLaser(false);
    return;
  }

  if (line == "PRINT") {
    debugPrintState();
    return;
  }

  int exPos = line.indexOf("ERR_X=");
  int eyPos = line.indexOf("ERR_Y=");

  if (exPos >= 0 && eyPos >= 0) {
    int commaPos = line.indexOf(',');

    if (commaPos > exPos) {
      String errXStr = line.substring(exPos + 6, commaPos);
      String errYStr = line.substring(eyPos + 6);

      int errX = errXStr.toInt();
      int errY = errYStr.toInt();

      applyTrackingError(errX, errY);
      return;
    }
  }

  if (DEBUG_SERIAL) {
    Serial.print("[WARN] Unrecognized line: ");
    Serial.println(line);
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
        if (DEBUG_SERIAL) {
          Serial.println("[WARN] Input buffer cleared");
        }
      }
    }
  }
}

// =====================================================
// Setup / Loop
// =====================================================
void setup() {
  Serial.begin(115200);
  delay(2000);

  pinMode(tiltPin, OUTPUT);
  pinMode(panPin, OUTPUT);
  pinMode(laserPin, OUTPUT);

  digitalWrite(tiltPin, LOW);
  digitalWrite(panPin, LOW);
  digitalWrite(laserPin, LOW);

  setLaser(false);
  centerTurret();

  if (DEBUG_SERIAL) {
    Serial.println("=== Nano ESP32 Turret Controller Start ===");
    Serial.println("Tunable velocity mode active");
    Serial.print("ERR_DEADBAND_X="); Serial.println(ERR_DEADBAND_X);
    Serial.print("ERR_DEADBAND_Y="); Serial.println(ERR_DEADBAND_Y);
    Serial.print("PAN_GAIN="); Serial.println(PAN_GAIN);
    Serial.print("TILT_GAIN="); Serial.println(TILT_GAIN);
    Serial.print("MAX_STEP_PAN="); Serial.println(MAX_STEP_PAN);
    Serial.print("MAX_STEP_TILT="); Serial.println(MAX_STEP_TILT);
    Serial.print("DAMPING_FACTOR="); Serial.println(DAMPING_FACTOR);
    Serial.print("COMMAND_TIMEOUT_MS="); Serial.println(COMMAND_TIMEOUT_MS);
    debugPrintState();
  }
  delay(2000)
  serial.println("[NANO] v4tuning-STABLE");
  serial.println("[NANO] v4tuning-STABLE");
  serial.println("[NANO] v4tuning-STABLE");
  serial.println("[NANO] v4tuning-STABLE");
  serial.println("[NANO] v4tuning-STABLE");
  serial.println("[NANO] v4tuning-STABLE");
}

void loop() {
  pollSerial();
  updateServoSlew();
  outputServoFrame(currentTilt, currentPan);
}
