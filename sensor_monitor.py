"""Receive the existing Arduino sensor sketches without sending load commands.

ADS1115 voltage is the voltage at A0, not a scaled battery voltage. Blocks marked
SIMULATED in Smart_Battery_Sorting are deliberately excluded from live readings.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections import deque

from hardware import DEFAULT_BAUD, MAX_LINE_BYTES, ProtocolError

ADS_PROFILE = "ADS1115 voltage sketch"
INA_PROFILE = "INA226 voltage/current sketch"
COMBINED_PROFILE = "Combined / Smart Battery Sorting sketch"
PROFILES = [ADS_PROFILE, INA_PROFILE, COMBINED_PROFILE]


class SensorTextParser:
    def __init__(self, profile: str = ADS_PROFILE) -> None:
        if profile not in PROFILES:
            raise ValueError("unknown sensor sketch format")
        self.profile = profile
        self.fields: dict = {}
        self.simulated = False
        self._in_live_block = False
        self._waiting_for_start = profile == COMBINED_PROFILE

    def _sample(self) -> dict | None:
        if not self.fields:
            return None
        result = {"type": "sensor_sample", "timestamp_ms": int(time.time() * 1000),
                  "received_monotonic": time.monotonic(), **self.fields}
        self.fields = {}
        if self._in_live_block or self.profile == COMBINED_PROFILE:
            self._waiting_for_start = True
        return result

    def feed(self, line: str) -> dict | None:
        text = line.strip()
        upper = text.upper()
        if upper == "LIVE SENSOR READINGS":
            self.simulated = False
            self.fields = {}
            self._in_live_block = True
            self._waiting_for_start = False
            return None
        if "SIMULAT" in upper or upper.startswith("MODE,V_INITIAL"):
            self.simulated = True
            self.fields = {}
            self._in_live_block = False
            return None
        if text.startswith(("---", "===")):
            sample = self._sample() if not self.simulated else None
            self._in_live_block = False
            return sample
        if self.simulated or ":" not in text:
            return None
        label, value_text = text.split(":", 1)
        label = label.strip().lower()
        # A serial connection may start halfway through an existing frame.
        # Wait for a header or the first field rather than emit a partial row.
        if self._waiting_for_start:
            if label not in ("ina226 bus voltage", "ina226 voltage"):
                return None
            self._waiting_for_start = False
        if label == "mosfet" and value_text.strip().upper() in ("OFF", "ON"):
            self.fields["mosfet_on"] = value_text.strip().upper() == "ON"
            return None
        fields = {
            "ina226 bus voltage": "bus_voltage_v", "ina226 voltage": "bus_voltage_v",
            "ads1115 a0 voltage": "adc_voltage_v", "ads1115 voltage": "adc_voltage_v",
            "ina226 current": "current_a", "current": "current_a",
            "temperature": "temperature_c", "adc value": "adc_counts",
            "power": "power_mw",
        }
        key = fields.get(label)
        if label == "voltage":
            key = "adc_voltage_v" if self.profile == ADS_PROFILE else "bus_voltage_v"
        if key is None:
            return None
        if value_text.strip().lower() in ("unavailable", "disconnected"):
            self.fields[key] = None
            return self._sample() if key == "temperature_c" else None
        match = re.fullmatch(r"\s*([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)\s*([a-zA-Z°]*)\s*", value_text)
        if not match:
            return None
        number = float(match[1])
        if not math.isfinite(number):
            return None
        unit = match[2].lower()
        if key == "current_a" and unit == "ma":
            number /= 1000.0
        self.fields[key] = int(number) if key == "adc_counts" else number
        if key == "temperature_c" or (
            self.profile == ADS_PROFILE and key == "adc_voltage_v" and not self._in_live_block
        ):
            return self._sample()
        return None


class SensorSerialDevice:
    """Read-only serial transport, with bounded samples and a diagnostic log."""

    kind = "ESP32 sensor monitor"

    def __init__(self, port: str, baud: int = DEFAULT_BAUD, profile: str = ADS_PROFILE) -> None:
        self.port, self.baud, self.profile = port, int(baud), profile
        self.connected = False
        self.last_error = ""
        self.last_rx = 0.0
        self.rx_count = 0
        self._serial = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._inbox: deque[dict] = deque(maxlen=6000)
        self._raw: deque[str] = deque(maxlen=100)
        self._parser = SensorTextParser(profile)

    def connect(self) -> None:
        import serial

        if self.connected:
            return
        try:
            connection = serial.Serial(port=None, baudrate=self.baud, timeout=.2)
            # Match the successful passive probe: no reset and no serial commands.
            connection.dtr = False
            connection.rts = False
            connection.port = self.port
            connection.open()
            self._serial = connection
        except Exception as exc:
            raise ProtocolError(f"Cannot open {self.port}. Close Arduino Serial Monitor or other serial apps. {exc}") from exc
        self.connected = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._read_loop, name="sensor-reader", daemon=True)
        self._thread.start()

    def _read_loop(self) -> None:
        pending = bytearray()
        dropping = False
        while not self._stop.is_set():
            try:
                chunk = self._serial.readline()
            except Exception as exc:
                self.last_error = f"Serial connection lost: {exc}"
                self.connected = False
                return
            if not chunk:
                continue
            self.last_rx = time.monotonic()
            # readline can time out between bytes; keep a partial line until LF.
            for byte in chunk:
                if byte != 10:
                    if not dropping:
                        pending.append(byte)
                        if len(pending) > MAX_LINE_BYTES:
                            pending.clear()
                            dropping = True
                    continue
                if dropping:
                    dropping = False
                    continue
                line = pending.decode("utf-8", errors="replace").strip()
                pending.clear()
                sample = self._parser.feed(line)
                with self._lock:
                    if line:
                        self._raw.append(line)
                    if sample is not None:
                        self._inbox.append(sample)
                        self.rx_count += 1

    def poll(self) -> list[dict]:
        with self._lock:
            result = list(self._inbox)
            self._inbox.clear()
        return result

    def raw_lines(self) -> list[str]:
        with self._lock:
            return list(self._raw)

    def disconnect(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)
        if self._serial:
            self._serial.close()
        self._serial = None
        self.connected = False
