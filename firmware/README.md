# ESP32 firmware

For the ESP32-S3 circuit with INA226 at 0x44, ADS1115 at 0x48 and GPIO 8/9/10,
use [the combined sensor sketch](cellwise_s3_sensors/README.md). It streams both
sensors and holds GPIO 10 LOW. It has no pulse commands or temperature dependency.

The JSON firmware below is a legacy INA219 design with different wiring. Its
pin assignments and test controls do not describe the current ESP32-S3 circuit.

Companion sketch for the CELLWISE dashboard (`Hardware Mode`). It speaks the JSON
protocol implemented in `../hardware.py` over USB serial at **115200 baud**.

> **Safety.** The limits in `protocol.h` are placeholders. Replace them from the
> datasheet of the cell you are testing and from your final hardware. Test with a
> resistor before connecting a cell, and never leave a test unattended.

## Libraries (Arduino IDE → Manage Libraries)

| Library | Version |
|---|---|
| Adafruit INA219 | ≥ 1.2.0 |
| OneWire | ≥ 2.3.8 |
| DallasTemperature | ≥ 3.9.0 |
| ArduinoJson | **7.x** (`JsonDocument` API) |

If you must use ArduinoJson 6.x, replace `JsonDocument doc;` with
`DynamicJsonDocument doc(2048);` in `pollSerial()`.

## Wiring

```
Cell +  ── fuse ──► INA219 VIN+      INA219 VIN- ──► MOSFET drain
MOSFET source ── 4.7 Ω / 10 W ──► Cell −        (common ground with ESP32)

INA219  SDA → GPIO21   SCL → GPIO22   VCC → 3V3
DS18B20 DQ  → GPIO4 (4.7 kΩ pull-up)  VDD → 3V3
MOSFET gate driver ← GPIO25 (220 Ω series, 10 kΩ to GND)
```

At 3.8 V across 4.7 Ω the current is ~0.8 A and the resistor dissipates ~3 W.
Do not raise the current without re-checking the resistor rating.

## What the firmware does

* Drives the MOSFET **off** as the first instruction of `setup()`.
* Streams telemetry at 10 Hz: voltage, current, temperature, state, MOSFET flag.
* Accepts only test-level commands: `START_TEST` (requires `"confirm": true`),
  `STOP_TEST`, `ABORT_TEST`, `RESET_TEST`, `PING`, `HELLO`, `GET_STATUS`.
  There is no command that switches the MOSFET directly.
* Enforces its own limits: max temperature, temperature rise, minimum voltage,
  maximum current, maximum duration, maximum pulse length.
* Drops the load and enters `FAULT` if no command arrives within
  `comms_timeout_ms` (2 s). The dashboard sends a heartbeat every ~0.9 s.

## Bring-up order

1. Power the board with **no cell**; confirm the gate is 0 V and telemetry says
   `mosfet_on:false`.
2. Connect a bench supply (3.8 V, 1 A limit) instead of the cell; start a test from
   the dashboard and check the measured current.
3. Press **Stop test** and confirm the gate drops immediately.
4. Unplug USB mid-test; the firmware must fault and switch off.
5. Only then connect a real cell, starting with a short pulse and low current.

## Protocol messages

Telemetry:

```json
{"type":"telemetry","device_id":"CELLWISE-001","cell_id":"CELL-001",
 "timestamp_ms":12500,"elapsed_ms":12500,"voltage_v":3.82,"current_a":0.85,
 "temperature_c":27.4,"mosfet_on":true,"test_state":"PULSE","seq":125}
```

Command:

```json
{"type":"command","command":"START_TEST","seq":3,"test_id":"T1","confirm":true,
 "params":{"cell_id":"CELL-001","rated_capacity_ah":2.5,"pulse_current_a":1.0,
           "pulse_duration_s":15,"rest_before_s":3,"rest_after_s":20,
           "n_pulses":1,"max_duration_s":120}}
```

The dashboard also sends `PING` during a test so the firmware's communication
watchdog does not fire.
