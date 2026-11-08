/*
 * CELLWISE ESP32 firmware — protocol definitions
 * ---------------------------------------------
 * Keep in sync with src/hardware/protocol.py (PROTOCOL_VERSION "1.0").
 *
 * Framing: one JSON object per line, UTF-8, '\n' terminated.
 * The device never accepts a command that directly switches the MOSFET.
 * It only accepts test-level commands and decides itself whether the
 * discharge path may be energised.
 */

#pragma once

#include <Arduino.h>
#include <math.h>

#define CELLWISE_PROTOCOL_VERSION "1.0"
#define CELLWISE_FIRMWARE_VERSION "1.0.0"

// ---------------------------------------------------------------------------
// Compile-time safety limits
// ---------------------------------------------------------------------------
// PLACEHOLDER VALUES. Derive every number below from the datasheet of the exact
// cell you are testing and from the final hardware design (fuse rating, MOSFET,
// wiring, resistor power rating). These are NOT universal safe limits.
//
// The dashboard keeps its own advisory copy; this one is authoritative.
struct SafetyLimits {
  float    maxCellTempC        = 45.0f;
  float    maxTempRiseC        = 15.0f;
  float    minCellVoltageV     = 3.00f;
  float    maxCurrentA         = 1.50f;
  uint32_t maxTestDurationMs   = 600000UL;   // 10 min
  uint32_t maxPulseDurationMs  = 30000UL;
  uint8_t  maxPulses           = 10;
  uint32_t commsTimeoutMs      = 2000UL;
};

enum TestState : uint8_t {
  ST_IDLE = 0,
  ST_ARMED,
  ST_REST,
  ST_PULSE,
  ST_COOLDOWN,
  ST_COMPLETE,
  ST_STOPPED,
  ST_ABORTED,
  ST_FAULT
};

inline const char* stateName(TestState s) {
  switch (s) {
    case ST_IDLE:     return "IDLE";
    case ST_ARMED:    return "ARMED";
    case ST_REST:     return "REST";
    case ST_PULSE:    return "PULSE";
    case ST_COOLDOWN: return "COOLDOWN";
    case ST_COMPLETE: return "COMPLETE";
    case ST_STOPPED:  return "STOPPED";
    case ST_ABORTED:  return "ABORTED";
    case ST_FAULT:    return "FAULT";
    default:          return "IDLE";
  }
}

struct TestConfig {
  char     testId[40]      = "";
  char     cellId[32]      = "CELL-001";
  float    ratedCapacityAh = 0.0f;
  float    pulseCurrentA   = 0.0f;
  uint32_t pulseMs         = 0;
  uint32_t restBeforeMs    = 0;
  uint32_t restAfterMs     = 0;
  uint8_t  pulses          = 0;
  uint32_t maxDurationMs   = 0;
  float    startSocPct     = -1.0f;
};

// Defined once in the .ino sketch.
extern SafetyLimits CW_LIMITS;

// ---------------------------------------------------------------------------
// JSON emission helpers
// ---------------------------------------------------------------------------
inline void jsonEscape(const char* in, char* out, size_t outLen) {
  size_t j = 0;
  for (size_t i = 0; in[i] != '\0' && j + 2 < outLen; ++i) {
    char c = in[i];
    if (c == '"' || c == '\\') { out[j++] = '\\'; }
    if ((unsigned char)c < 0x20) { continue; }
    out[j++] = c;
  }
  out[j] = '\0';
}

inline void sendEvent(const char* event, const char* message, const char* severity) {
  Serial.printf(
      "{\"type\":\"event\",\"event\":\"%s\",\"message\":\"%s\",\"severity\":\"%s\","
      "\"timestamp_ms\":%lu}\n",
      event, message, severity, (unsigned long)millis());
}

inline void sendError(const char* code, const char* message) {
  Serial.printf(
      "{\"type\":\"error\",\"code\":\"%s\",\"message\":\"%s\",\"timestamp_ms\":%lu}\n",
      code, message, (unsigned long)millis());
}

inline void sendAck(const char* command, const char* status, long seq, const char* detail) {
  Serial.printf(
      "{\"type\":\"ack\",\"command\":\"%s\",\"status\":\"%s\",\"seq\":%ld,"
      "\"detail\":\"%s\",\"timestamp_ms\":%lu}\n",
      command, status, seq, detail, (unsigned long)millis());
}

inline void sendHello(const char* deviceId) {
  Serial.printf(
      "{\"type\":\"hello\",\"device_id\":\"%s\",\"firmware\":\"%s\","
      "\"protocol_version\":\"%s\",\"sensors\":{\"ina219\":true,\"ds18b20\":true,"
      "\"mosfet_feedback\":true},\"limits\":{\"max_cell_temp_c\":%.1f,"
      "\"max_temp_rise_c\":%.1f,\"min_cell_voltage_v\":%.2f,"
      "\"max_discharge_current_a\":%.2f,\"max_test_duration_s\":%.1f,"
      "\"max_pulse_duration_s\":%.1f,\"max_pulses\":%u,\"comms_timeout_ms\":%lu},"
      "\"timestamp_ms\":%lu}\n",
      deviceId, CELLWISE_FIRMWARE_VERSION, CELLWISE_PROTOCOL_VERSION,
      CW_LIMITS.maxCellTempC, CW_LIMITS.maxTempRiseC, CW_LIMITS.minCellVoltageV,
      CW_LIMITS.maxCurrentA, CW_LIMITS.maxTestDurationMs / 1000.0f,
      CW_LIMITS.maxPulseDurationMs / 1000.0f, CW_LIMITS.maxPulses,
      (unsigned long)CW_LIMITS.commsTimeoutMs, (unsigned long)millis());
}

inline void sendLimitsAck(const char* command, long seq) {
  Serial.printf(
      "{\"type\":\"ack\",\"command\":\"%s\",\"status\":\"ok\",\"seq\":%ld,"
      "\"detail\":\"limits\",\"limits\":{\"max_cell_temp_c\":%.1f,"
      "\"max_temp_rise_c\":%.1f,\"min_cell_voltage_v\":%.2f,"
      "\"max_discharge_current_a\":%.2f,\"max_test_duration_s\":%.1f,"
      "\"max_pulse_duration_s\":%.1f,\"max_pulses\":%u,\"comms_timeout_ms\":%lu},"
      "\"timestamp_ms\":%lu}\n",
      command, seq, CW_LIMITS.maxCellTempC, CW_LIMITS.maxTempRiseC,
      CW_LIMITS.minCellVoltageV, CW_LIMITS.maxCurrentA,
      CW_LIMITS.maxTestDurationMs / 1000.0f, CW_LIMITS.maxPulseDurationMs / 1000.0f,
      CW_LIMITS.maxPulses, (unsigned long)CW_LIMITS.commsTimeoutMs,
      (unsigned long)millis());
}

inline void sendTelemetry(const char* deviceId, const char* cellId, TestState state,
                          float voltageV, float currentA, float tempC,
                          bool mosfetOn, uint32_t elapsedMs, float resistanceMilliOhm,
                          uint32_t seq) {
  if (resistanceMilliOhm > 0.0f && isfinite(resistanceMilliOhm)) {
    Serial.printf(
        "{\"type\":\"telemetry\",\"device_id\":\"%s\",\"cell_id\":\"%s\","
        "\"timestamp_ms\":%lu,\"elapsed_ms\":%lu,\"voltage_v\":%.4f,"
        "\"current_a\":%.4f,\"temperature_c\":%.2f,\"mosfet_on\":%s,"
        "\"test_state\":\"%s\",\"resistance_mohm\":%.2f,\"seq\":%lu}\n",
        deviceId, cellId, (unsigned long)millis(), (unsigned long)elapsedMs,
        voltageV, currentA, tempC, mosfetOn ? "true" : "false", stateName(state),
        resistanceMilliOhm, (unsigned long)seq);
  } else {
    Serial.printf(
        "{\"type\":\"telemetry\",\"device_id\":\"%s\",\"cell_id\":\"%s\","
        "\"timestamp_ms\":%lu,\"elapsed_ms\":%lu,\"voltage_v\":%.4f,"
        "\"current_a\":%.4f,\"temperature_c\":%.2f,\"mosfet_on\":%s,"
        "\"test_state\":\"%s\",\"seq\":%lu}\n",
        deviceId, cellId, (unsigned long)millis(), (unsigned long)elapsedMs,
        voltageV, currentA, tempC, mosfetOn ? "true" : "false", stateName(state),
        (unsigned long)seq);
  }
}
