"""Hardware interface for the future ESP32 pulse-test rig.

Kept deliberately small and separate from the UI:

    SerialDevice  - real ESP32 over USB serial (JSON lines)
    list_ports()  - available serial ports
    pulse_features() - the four summary features from a completed test

The dashboard never switches the MOSFET directly: it can only request a test,
and the ESP32 validates that request against its own compiled safety limits.

Protocol (must match firmware/cellwise_esp32/protocol.h)
--------------------------------------------------------
host -> device:  {"type":"command","command":"START_TEST","seq":1,
                  "test_id":"T1","confirm":true,"params":{...}}
device -> host:  {"type":"telemetry","device_id":...,"voltage_v":..., ...}
                 {"type":"ack","command":"START_TEST","status":"ok",...}
                 {"type":"event","event":"TEST_COMPLETE",...}
"""

from __future__ import annotations

import json
import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from data_loader import summarise_window

PROTOCOL_VERSION = "1.0"
MAX_LINE_BYTES = 4096
DEFAULT_BAUD = 115200
VALID_STATES = {
    "IDLE", "ARMED", "REST", "PULSE", "COOLDOWN",
    "COMPLETE", "STOPPED", "ABORTED", "FAULT",
}

# Placeholder bench limits. They must match the firmware and be replaced with
# values from the datasheet of the cell under test.
SAFETY_LIMITS = {
    "max_cell_temp_c": 45.0,
    "max_temp_rise_c": 15.0,
    "min_cell_voltage_v": 3.00,
    "max_discharge_current_a": 1.50,
    "max_test_duration_s": 600.0,
    "max_pulse_duration_s": 30.0,
    "max_pulses": 10,
    "comms_timeout_ms": 2000,
}


# --------------------------------------------------------------------------- #
# Protocol helpers
# --------------------------------------------------------------------------- #
class ProtocolError(ValueError):
    pass


def encode(message: dict) -> bytes:
    try:
        text = json.dumps(message, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ProtocolError(f"message is not JSON-serialisable: {exc}") from exc
    if len(text.encode("utf-8")) > MAX_LINE_BYTES:
        raise ProtocolError("message too long")
    return (text + "\n").encode("utf-8")


def decode(line: str | bytes) -> dict | None:
    if isinstance(line, (bytes, bytearray)):
        if len(line) > MAX_LINE_BYTES:
            raise ProtocolError("line too long")
        line = line.decode("utf-8", errors="replace")
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    try:
        message = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"invalid JSON: {exc}") from exc
    if not isinstance(message, dict) or "type" not in message:
        raise ProtocolError("message must be an object with a 'type'")

    kind = message["type"]
    if kind == "telemetry":
        for key in ("voltage_v", "current_a", "temperature_c"):
            value = message.get(key)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                raise ProtocolError(f"telemetry field {key} must be a finite number")
        if not 0.0 <= float(message["voltage_v"]) <= 5.0:
            raise ProtocolError("voltage outside 0-5 V")
        if not -15.0 <= float(message["current_a"]) <= 15.0:
            raise ProtocolError("current outside -15..15 A")
        if not -40.0 <= float(message["temperature_c"]) <= 125.0:
            raise ProtocolError("temperature outside -40..125 C")
        state = str(message.get("test_state", "IDLE")).upper()
        if state not in VALID_STATES:
            raise ProtocolError(f"unknown test_state {state!r}")
        message["test_state"] = state
        message["mosfet_on"] = bool(message.get("mosfet_on", False))
    elif kind == "ack":
        if message.get("status") not in {"ok", "rejected", "error", "unsupported"}:
            raise ProtocolError("unknown ack status")
    elif kind not in {"hello", "event", "error", "command"}:
        raise ProtocolError(f"unknown message type {kind!r}")
    return message


@dataclass
class TestParams:
    cell_id: str = "CELL-001"
    rated_capacity_ah: float = 2.5
    pulse_current_a: float = 1.0
    pulse_duration_s: float = 15.0
    rest_before_s: float = 3.0
    rest_after_s: float = 20.0
    max_duration_s: float = 120.0

    def as_payload(self) -> dict:
        return {
            "cell_id": self.cell_id,
            "rated_capacity_ah": self.rated_capacity_ah,
            "pulse_current_a": self.pulse_current_a,
            "pulse_duration_s": self.pulse_duration_s,
            "rest_before_s": self.rest_before_s,
            "rest_after_s": self.rest_after_s,
            "n_pulses": 1,
            "max_duration_s": self.max_duration_s,
        }

    def problems(self) -> list[str]:
        issues = []
        if not (0 < self.pulse_current_a <= SAFETY_LIMITS["max_discharge_current_a"]):
            issues.append(f"current must be 0-{SAFETY_LIMITS['max_discharge_current_a']} A")
        if not (0 < self.pulse_duration_s <= SAFETY_LIMITS["max_pulse_duration_s"]):
            issues.append(f"pulse must be 0-{SAFETY_LIMITS['max_pulse_duration_s']} s")
        if self.rest_after_s < 1:
            issues.append("rest after the pulse must be at least 1 s")
        if self.rated_capacity_ah <= 0:
            issues.append("rated capacity must be positive")
        return issues


# --------------------------------------------------------------------------- #
# Device base
# --------------------------------------------------------------------------- #
class Device:
    kind = "device"

    def __init__(self) -> None:
        self._inbox: deque[dict] = deque(maxlen=20000)
        self._lock = threading.Lock()
        self._seq = 0
        self.connected = False
        self.info: dict = {}
        self.last_error = ""
        self.last_rx = 0.0
        self.rx_count = 0

    # -- transport --------------------------------------------------------- #
    def send(self, command: str, **fields) -> int:
        if not self.connected:
            raise ProtocolError("device is not connected")
        self._seq += 1
        message = {
            "type": "command",
            "command": command,
            "seq": self._seq,
            "timestamp_ms": int(time.time() * 1000),
            **fields,
        }
        decode(encode(message))  # validate before sending
        self._write(encode(message))
        return self._seq

    def _write(self, payload: bytes) -> None:
        raise NotImplementedError

    def poll(self) -> list[dict]:
        with self._lock:
            items = list(self._inbox)
            self._inbox.clear()
        return items

    def _push(self, message: dict) -> None:
        with self._lock:
            self._inbox.append(message)
        self.rx_count += 1
        self.last_rx = time.monotonic()
        if message.get("type") == "hello":
            self.info = message

    def seconds_since_rx(self) -> float:
        return math.inf if self.last_rx == 0 else time.monotonic() - self.last_rx

    # -- commands ---------------------------------------------------------- #
    def start_test(self, params: TestParams, test_id: str) -> int:
        return self.send("START_TEST", test_id=test_id, confirm=True, params=params.as_payload())

    def stop_test(self) -> int:
        return self.send("ABORT_TEST")

    def ping(self) -> int:
        return self.send("PING")

    def connect(self) -> None:
        raise NotImplementedError

    def disconnect(self) -> None:
        self.connected = False


# --------------------------------------------------------------------------- #
# Real hardware
# --------------------------------------------------------------------------- #
class SerialDevice(Device):
    kind = "ESP32 (USB serial)"

    def __init__(self, port: str, baud: int = DEFAULT_BAUD) -> None:
        super().__init__()
        self.port = port
        self.baud = int(baud)
        self._serial = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def connect(self) -> None:
        try:
            import serial
        except ImportError as exc:
            raise ProtocolError("pyserial is not installed (pip install pyserial)") from exc
        try:
            self._serial = serial.Serial(self.port, self.baud, timeout=0.1, write_timeout=1.0)
        except Exception as exc:  # noqa: BLE001
            raise ProtocolError(f"cannot open {self.port}: {exc}") from exc

        self.connected = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._read_loop, name="serial-reader", daemon=True)
        self._thread.start()
        try:
            self.send("HELLO")
        except ProtocolError:
            pass

    def disconnect(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:  # noqa: BLE001
                pass
        self._serial = None
        self.connected = False

    def _write(self, payload: bytes) -> None:
        if self._serial is None:
            raise ProtocolError("serial port is closed")
        try:
            self._serial.write(payload)
            self._serial.flush()
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            raise ProtocolError(f"serial write failed: {exc}") from exc

    def _read_loop(self) -> None:
        buffer = bytearray()
        while not self._stop.is_set():
            try:
                chunk = self._serial.readline() if self._serial is not None else b""
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"serial read failed: {exc}"
                self.connected = False
                return
            if not chunk:
                if self._serial is not None and not self._serial.is_open:
                    self.last_error = "serial port closed unexpectedly"
                    self.connected = False
                    return
                continue
            buffer.extend(chunk)
            if len(buffer) > MAX_LINE_BYTES:
                buffer.clear()
                self.last_error = "line buffer overflow"
                continue
            while b"\n" in buffer:
                raw, _, rest = buffer.partition(b"\n")
                buffer = bytearray(rest)
                try:
                    message = decode(raw)
                except ProtocolError as exc:
                    self.last_error = str(exc)
                    continue
                if message is not None:
                    self._push(message)

    @staticmethod
    def list_ports() -> list[dict]:
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        return [
            {"device": p.device, "description": p.description or ""}
            for p in list_ports.comports()
        ]


def list_ports() -> list[dict]:
    return SerialDevice.list_ports()


# --------------------------------------------------------------------------- #
# Feature extraction for a completed test
# --------------------------------------------------------------------------- #
def pulse_features(rows: list[dict]) -> dict:
    """Turn collected telemetry into the same four summary features.

    Samples with no current (the rests) are ignored by `summarise_window`, so
    the result describes the pulse window only.
    """
    if len(rows) < 10:
        raise ValueError("not enough telemetry samples")
    time_s = np.array([float(r.get("elapsed_ms", 0.0)) / 1000.0 for r in rows])
    voltage = np.array([float(r.get("voltage_v", np.nan)) for r in rows])
    current = np.array([float(r.get("current_a", np.nan)) for r in rows])
    temp = np.array([float(r.get("temperature_c", np.nan)) for r in rows])
    order = np.argsort(time_s)
    return summarise_window(time_s[order], voltage[order], current[order], temp[order])
