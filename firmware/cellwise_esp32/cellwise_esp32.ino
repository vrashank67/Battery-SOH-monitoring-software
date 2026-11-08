/*
 * CELLWISE — ESP32 pulse-test controller
 * =====================================
 * Companion firmware for the CELLWISE dashboard (protocol version 1.0).
 *
 * Hardware
 *   ESP32 DevKit V1 (or ESP32-S3)
 *   INA219 high-side current/voltage monitor  (I2C 0x40)
 *   DS18B20 temperature sensor                (OneWire)
 *   N-channel logic-level MOSFET + gate driver
 *   4.7 ohm / 10 W discharge resistor (final value subject to validation)
 *
 * Required libraries (Library Manager)
 *   Adafruit INA219              (>= 1.2.0)
 *   OneWire                      (>= 2.3.8)
 *   DallasTemperature            (>= 3.9.0)
 *   ArduinoJson                  (7.x  — API: JsonDocument)
 *
 * ---------------------------------------------------------------------------
 * SAFETY MODEL — read before powering a real cell
 * ---------------------------------------------------------------------------
 * 1. The MOSFET is switched OFF at the very first line of setup(), before
 *    anything else, and again on every fault.
 * 2. No serial command can switch the MOSFET directly. Only START_TEST can
 *    energise the load, and only after the firmware validates every parameter
 *    against its own compile-time limits.
 * 3. If no valid command or heartbeat arrives within CW_LIMITS.commsTimeoutMs
 *    during a test, the load is switched off and the device enters FAULT.
 * 4. Limits below are PLACEHOLDERS. Replace them using the datasheet of the
 *    exact cell under test and the final hardware design. They are not
 *    universal safe values.
 * 5. Capacity-based SOH does not certify a cell as safe for reuse. Use a fuse,
 *    correct wiring, a fire-safe surface and never leave a test unattended.
 *
 * Wiring (see firmware/README.md for the diagram)
 *   Cell +  ->  fuse  ->  INA219 VIN+       INA219 VIN-  ->  MOSFET drain
 *   MOSFET source -> 4.7R 10W -> Cell -
 *   INA219 VCC/GND -> 3V3/GND, SDA -> GPIO21, SCL -> GPIO22
 *   DS18B20 VDD/GND -> 3V3/GND, DQ -> GPIO4 (4.7k pull-up to 3V3)
 *   MOSFET gate driver input <- GPIO25 (220R series, 10k pulldown to GND)
 *   ESP32 GND and cell negative MUST be common.
 */

#include <Wire.h>
#include <Adafruit_INA219.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <ArduinoJson.h>

#include "protocol.h"

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------
static constexpr char DEVICE_ID[] = "CELLWISE-001";

static constexpr uint8_t PIN_SDA = 21;
static constexpr uint8_t PIN_SCL = 22;
static constexpr uint8_t PIN_ONEWIRE = 4;
static constexpr uint8_t PIN_MOSFET = 25;

// Set to LOW if your gate driver inverts the logic level.
static constexpr uint8_t MOSFET_ON_LEVEL = HIGH;

// Battery sense is on the INA219 bus-voltage input.
static constexpr uint32_t SAMPLE_INTERVAL_MS = 100;   // 10 Hz telemetry
static constexpr uint32_t TEMP_INTERVAL_MS = 1000;    // DS18B20 conversion time
static constexpr size_t MAX_LINE = 1024;

// PLACEHOLDER LIMITS — see the safety note above.
SafetyLimits CW_LIMITS;

Adafruit_INA219 ina219(0x40);
OneWire oneWire(PIN_ONEWIRE);
DallasTemperature tempSensors(&oneWire);

// ---------------------------------------------------------------------------
// Runtime state
// ---------------------------------------------------------------------------
TestState state = ST_IDLE;
TestConfig cfg;

uint32_t stateEnteredMs = 0;
uint32_t testStartMs = 0;
uint32_t lastCommandMs = 0;
uint32_t lastSampleMs = 0;
uint32_t lastTempMs = 0;
uint32_t telemetrySeq = 0;
uint8_t pulseIndex = 0;

float cachedTempC = NAN;
float baselineTempC = NAN;
float lastRestVoltage = NAN;
bool loadOn = false;
bool tempConversionPending = false;
char lastFault[96] = "";

static char lineBuffer[MAX_LINE];
static size_t lineLength = 0;

// ---------------------------------------------------------------------------
// Output control
// ---------------------------------------------------------------------------
void setLoad(bool on) {
  // Fail-safe: this is the ONLY place that writes the gate pin.
  digitalWrite(PIN_MOSFET, on ? MOSFET_ON_LEVEL : (MOSFET_ON_LEVEL == HIGH ? LOW : HIGH));
  loadOn = on;
}

bool isActive(TestState s) {
  return s == ST_REST || s == ST_PULSE || s == ST_COOLDOWN || s == ST_ARMED;
}

// ---------------------------------------------------------------------------
// Sensors
// ---------------------------------------------------------------------------
void requestTemperature() {
  tempSensors.requestTemperatures();
  tempConversionPending = true;
}

void updateTemperature() {
  if (!tempConversionPending) return;
  float t = tempSensors.getTempCByIndex(0);
  if (t > -50.0f && t < 120.0f) {
    cachedTempC = t;
  }
  tempConversionPending = false;
}

void readElectrical(float &voltageV, float &currentA) {
  voltageV = ina219.getBusVoltage_V();
  currentA = fabsf(ina219.getCurrent_mA() / 1000.0f);
  if (!isfinite(voltageV)) voltageV = 0.0f;
  if (!isfinite(currentA)) currentA = 0.0f;
}

// ---------------------------------------------------------------------------
// Faults
// ---------------------------------------------------------------------------
void enterFault(const char *reason) {
  setLoad(false);
  state = ST_FAULT;
  stateEnteredMs = millis();
  strlcpy(lastFault, reason, sizeof(lastFault));
  sendEvent("FAULT", reason, "critical");
}

// ---------------------------------------------------------------------------
// State machine
// ---------------------------------------------------------------------------
void enterState(TestState next) {
  state = next;
  stateEnteredMs = millis();
  sendEvent(stateName(next), "state transition", "info");
}

void startTest(const TestConfig &c) {
  cfg = c;
  pulseIndex = 0;
  baselineTempC = NAN;
  lastRestVoltage = NAN;
  testStartMs = millis();
  setLoad(false);
  enterState(ST_REST);
  sendEvent("TEST_STARTED", cfg.testId, "info");
}

void finishTest(TestState finalState) {
  setLoad(false);
  state = finalState;
  stateEnteredMs = millis();
  sendEvent(stateName(finalState), "test finished", "info");
}

void runStateMachine() {
  const uint32_t now = millis();
  if (!isActive(state)) return;

  const uint32_t elapsed = now - testStartMs;
  if (elapsed > cfg.maxDurationMs) {
    enterFault("maximum test duration exceeded");
    return;
  }

  switch (state) {
    case ST_REST:
      if (now - stateEnteredMs >= cfg.restBeforeMs) {
        setLoad(true);
        enterState(ST_PULSE);
      }
      break;

    case ST_PULSE:
      if (now - stateEnteredMs >= cfg.pulseMs) {
        setLoad(false);
        pulseIndex++;
        if (pulseIndex >= cfg.pulses) {
          enterState(ST_COOLDOWN);
        } else {
          enterState(ST_REST);
          stateEnteredMs = millis();
          // subsequent rests use restAfterMs
          cfg.restBeforeMs = cfg.restAfterMs;
        }
      }
      break;

    case ST_COOLDOWN:
      if (now - stateEnteredMs >= cfg.restAfterMs) {
        finishTest(ST_COMPLETE);
      }
      break;

    default:
      break;
  }
}

// ---------------------------------------------------------------------------
// Continuous safety enforcement (independent of the dashboard)
// ---------------------------------------------------------------------------
void enforceSafety(float voltageV, float currentA, float tempC) {
  const uint32_t now = millis();

  if (isActive(state) && (now - lastCommandMs) > CW_LIMITS.commsTimeoutMs) {
    enterFault("communication timeout: no command received");
    return;
  }

  if (!loadOn) return;

  if (voltageV < CW_LIMITS.minCellVoltageV) {
    enterFault("cell voltage below cut-off");
    return;
  }
  if (isfinite(tempC) && tempC > CW_LIMITS.maxCellTempC) {
    enterFault("cell temperature above limit");
    return;
  }
  if (isfinite(tempC) && isfinite(baselineTempC) && (tempC - baselineTempC) > CW_LIMITS.maxTempRiseC) {
    enterFault("temperature rise above limit");
    return;
  }
  if (currentA > CW_LIMITS.maxCurrentA) {
    enterFault("discharge current above limit");
    return;
  }
  if (voltageV <= 0.2f) {
    enterFault("voltage sense lost while load is on");
    return;
  }
}

// ---------------------------------------------------------------------------
// Sampling
// ---------------------------------------------------------------------------
void sampleAndEmit() {
  float voltageV = 0.0f;
  float currentA = 0.0f;
  readElectrical(voltageV, currentA);
  updateTemperature();

  const float tempC = cachedTempC;
  if (!isfinite(baselineTempC) && isfinite(tempC)) baselineTempC = tempC;

  if (!loadOn && voltageV > 0.5f) {
    lastRestVoltage = voltageV;
  }

  float resistance = NAN;
  if (state == ST_PULSE && currentA > 0.02f && isfinite(lastRestVoltage)) {
    resistance = 1000.0f * (lastRestVoltage - voltageV) / currentA;
    if (resistance < 0.0f) resistance = NAN;
  }

  const uint32_t elapsed = isActive(state) ? (millis() - testStartMs) : 0;
  sendTelemetry(DEVICE_ID, cfg.cellId, state, voltageV, currentA, tempC,
                loadOn, elapsed, resistance, telemetrySeq++);

  enforceSafety(voltageV, currentA, tempC);
}

// ---------------------------------------------------------------------------
// Command handling
// ---------------------------------------------------------------------------
bool validateTestConfig(const TestConfig &c, char *why, size_t whyLen) {
  if (c.pulseMs == 0) { snprintf(why, whyLen, "pulse_duration_s must be > 0"); return false; }
  if (c.pulseMs > CW_LIMITS.maxPulseDurationMs) {
    snprintf(why, whyLen, "pulse duration above device limit"); return false;
  }
  if (c.pulseCurrentA <= 0.0f) { snprintf(why, whyLen, "pulse_current_a must be > 0"); return false; }
  if (c.pulseCurrentA > CW_LIMITS.maxCurrentA) {
    snprintf(why, whyLen, "pulse current above device limit"); return false;
  }
  if (c.pulses < 1 || c.pulses > CW_LIMITS.maxPulses) {
    snprintf(why, whyLen, "pulse count outside device limits"); return false;
  }
  if (c.maxDurationMs == 0 || c.maxDurationMs > CW_LIMITS.maxTestDurationMs) {
    snprintf(why, whyLen, "test duration above device limit"); return false;
  }
  if (c.restAfterMs < 1000) {
    snprintf(why, whyLen, "rest_after_s must be >= 1 s"); return false;
  }
  if (c.ratedCapacityAh <= 0.0f) {
    snprintf(why, whyLen, "rated_capacity_ah must be > 0"); return false;
  }
  return true;
}

void handleCommand(JsonDocument &doc) {
  const char *command = doc["command"] | "";
  const long seq = doc["seq"] | 0L;
  lastCommandMs = millis();

  if (strcmp(command, "HELLO") == 0) {
    sendHello(DEVICE_ID);
    sendAck(command, "ok", seq, "identity");
    return;
  }
  if (strcmp(command, "PING") == 0) {
    sendAck(command, "ok", seq, "pong");
    return;
  }
  if (strcmp(command, "GET_STATUS") == 0) {
    char detail[48];
    snprintf(detail, sizeof(detail), "state=%s load=%d", stateName(state), loadOn ? 1 : 0);
    sendAck(command, "ok", seq, detail);
    return;
  }
  if (strcmp(command, "GET_LIMITS") == 0) {
    sendLimitsAck(command, seq);
    return;
  }
  if (strcmp(command, "START_TEST") == 0) {
    if (isActive(state)) { sendAck(command, "rejected", seq, "a test is already running"); return; }
    if (!(doc["confirm"].is<bool>() && doc["confirm"].as<bool>())) {
      sendAck(command, "rejected", seq, "confirm flag missing");
      return;
    }
    const bool paramsPresent = doc["params"].is<JsonObjectConst>();
    if (!paramsPresent) { sendAck(command, "rejected", seq, "params missing"); return; }

    TestConfig c;
    strlcpy(c.testId, doc["test_id"] | "TEST", sizeof(c.testId));
    JsonObjectConst p = doc["params"].as<JsonObjectConst>();
    strlcpy(c.cellId, p["cell_id"] | "CELL-001", sizeof(c.cellId));
    c.ratedCapacityAh = p["rated_capacity_ah"] | 0.0f;
    c.pulseCurrentA = p["pulse_current_a"] | 0.0f;
    c.pulseMs = (uint32_t)((p["pulse_duration_s"] | 0.0f) * 1000.0f);
    c.restBeforeMs = (uint32_t)((p["rest_before_s"] | 5.0f) * 1000.0f);
    c.restAfterMs = (uint32_t)((p["rest_after_s"] | 30.0f) * 1000.0f);
    c.pulses = (uint8_t)(p["n_pulses"] | 1);
    c.maxDurationMs = (uint32_t)((p["max_duration_s"] | 600.0f) * 1000.0f);
    c.startSocPct = p["soc_pct"] | -1.0f;

    char why[96] = "";
    if (!validateTestConfig(c, why, sizeof(why))) {
      sendAck(command, "rejected", seq, why);
      return;
    }

    startTest(c);
    sendAck(command, "ok", seq, "armed");
    return;
  }
  if (strcmp(command, "STOP_TEST") == 0) {
    if (!isActive(state)) { sendAck(command, "rejected", seq, "no test running"); return; }
    finishTest(ST_STOPPED);
    sendAck(command, "ok", seq, "stopped");
    return;
  }
  if (strcmp(command, "ABORT_TEST") == 0) {
    finishTest(ST_ABORTED);
    sendAck(command, "ok", seq, "aborted");
    return;
  }
  if (strcmp(command, "RESET_TEST") == 0) {
    if (isActive(state)) { sendAck(command, "rejected", seq, "abort the running test first"); return; }
    setLoad(false);
    state = ST_IDLE;
    stateEnteredMs = millis();
    lastFault[0] = '\0';
    sendEvent("RESET", "device reset to IDLE", "info");
    sendAck(command, "ok", seq, "reset");
    return;
  }

  sendAck(command, "unsupported", seq, "unknown command");
}

void pollSerial() {
  while (Serial.available() > 0) {
    const char ch = (char)Serial.read();
    if (ch == '\n') {
      lineBuffer[lineLength] = '\0';
      if (lineLength > 0) {
        JsonDocument doc;
        const DeserializationError err = deserializeJson(doc, lineBuffer);
        if (err) {
          sendError("PROTOCOL", err.c_str());
        } else if (doc["type"].is<const char *>() && strcmp(doc["type"] | "", "command") == 0) {
          handleCommand(doc);
        } else {
          sendError("PROTOCOL", "expected a command message");
        }
      }
      lineLength = 0;
    } else if (ch != '\r') {
      if (lineLength < MAX_LINE - 1) {
        lineBuffer[lineLength++] = ch;
      } else {
        lineLength = 0;
        sendError("LINE_OVERFLOW", "command line too long");
      }
    }
  }
}

// ---------------------------------------------------------------------------
// Setup / loop
// ---------------------------------------------------------------------------
void setup() {
  // 1. Make the cell safe before anything else can happen.
  pinMode(PIN_MOSFET, OUTPUT);
  digitalWrite(PIN_MOSFET, MOSFET_ON_LEVEL == HIGH ? LOW : HIGH);
  loadOn = false;

  Serial.begin(115200);
  delay(50);

  Wire.begin(PIN_SDA, PIN_SCL);
  if (!ina219.begin()) {
    sendError("INA219", "INA219 not found on I2C");
  } else {
    ina219.setCalibration_32V_2A();
  }

  tempSensors.begin();
  tempSensors.setWaitForConversion(false);
  tempSensors.setResolution(11);

  lastCommandMs = millis();
  state = ST_IDLE;
  sendHello(DEVICE_ID);
  sendEvent("BOOT", "CELLWISE controller ready, load off", "info");
}

void loop() {
  pollSerial();

  const uint32_t now = millis();
  if (now - lastTempMs >= TEMP_INTERVAL_MS) {
    lastTempMs = now;
    requestTemperature();
  }
  if (now - lastSampleMs >= SAMPLE_INTERVAL_MS) {
    lastSampleMs = now;
    sampleAndEmit();
  }

  runStateMachine();
}
