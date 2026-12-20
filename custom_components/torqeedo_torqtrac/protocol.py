"""Torqeedo TorqTrac BLE frame parsing.

Pure Python (no Home Assistant imports) so it can be unit-tested and reused by
tools/capture.py.

Derived from decompiling the official Android TorqTrac app (BluetoothLeService,
TorqeedoBusMessage, CRC8). Fields marked INFERRED were not stated in the app and
must be confirmed against a real motor.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

SERVICE_UUID = "746f7271-7472-6163-5f64-6973706c6179"  # ASCII "torqtrac_display"
CHAR_DISPLAY_1 = "746f7271-7472-6163-5f64-6973706c5f31"
CHAR_DISPLAY_2 = "746f7271-7472-6163-5f64-6973706c5f32"

# Standard Device Information service characteristics (read once, best effort)
CHAR_MANUFACTURER = "00002a29-0000-1000-8000-00805f9b34fb"
CHAR_MODEL = "00002a24-0000-1000-8000-00805f9b34fb"
CHAR_DEVICE_NAME = "00002a00-0000-1000-8000-00805f9b34fb"

MIN_FRAME_LEN = 31  # CRC lives at index 30
CRC_START = 1
CRC_LEN = 29  # CRC covers bytes 1..29
CRC_INDEX = 30

# Both official apps count the motor as running from this power when recording a trip
RUNNING_MIN_WATTS = 10

# Messages are framed as AC ... AD. A payload or CRC byte equal to AC, AD or AE is sent
# as AE followed by the byte XOR 0x80, which shifts everything after it by one.
ESCAPE = 0xAE
ESCAPE_XOR = 0x80


def crc8_maxim(data: bytes, crc: int = 0) -> int:
    """Dallas/Maxim 1-Wire CRC-8 (poly 0x31 reflected = 0x8C), as in the app."""
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc & 0xFF


def unescape(frame: bytes) -> bytes:
    """Undo byte stuffing so that field offsets are fixed again."""
    out = bytearray()
    escaped = False
    for byte in frame:
        if escaped:
            out.append(byte ^ ESCAPE_XOR)
            escaped = False
        elif byte == ESCAPE:
            escaped = True
        else:
            out.append(byte)
    return bytes(out)


def _u16(data: bytes, i: int) -> int:
    return (data[i] << 8) | data[i + 1]


def _s16(data: bytes, i: int) -> int:
    value = _u16(data, i)
    return value - 0x10000 if value & 0x8000 else value


def _bit(data: bytes, byte_index: int, bit: int) -> bool:
    return bool(data[byte_index] & (1 << bit))


@dataclass(frozen=True)
class TorqtracData:
    """One decoded message. Optional fields are None when the motor flags them invalid."""

    raw: bytes  # as received, before unescaping
    error_raw: int  # byte 6; 0 means no error
    charging: bool
    setup_mode: bool
    gps_searching: bool
    battery_percent: int | None
    voltage_raw: int  # INFERRED: units of 0.01 V
    current_raw: int  # INFERRED: signed, units of 0.1 A
    motor_rpm: int  # INFERRED: follows the throttle, but the official apps never read it
    speed_knots: float | None
    range_nm: float | None
    range_minutes: int | None

    @property
    def error_code(self) -> int | None:
        """The hex digits of the error byte read as decimal, so 0x21 is code 21.

        None if they are not a decimal number. Guessing one could name a different error.
        """
        digits = f"{self.error_raw:x}"
        return int(digits) if digits.isdecimal() else None

    @property
    def voltage(self) -> float:
        return self.voltage_raw / 100

    @property
    def current(self) -> float:
        return self.current_raw / 10

    @property
    def battery_info_missing(self) -> bool:
        # The official app takes this to mean that the battery was never set up.
        return self.battery_percent is None

    @property
    def motor_running(self) -> bool:
        # Either value can drop to 0 for a message while the motor turns.
        return self.motor_rpm > 0 or self.power_w >= RUNNING_MIN_WATTS

    @property
    def power_w(self) -> int:
        # Same formula as the app: (raw_v * raw_a + 500) / 1000. It yields watts only
        # if voltage is 0.01 V and current is 0.1 A, which is what supports the
        # INFERRED scaling above.
        return (self.voltage_raw * self.current_raw + 500) // 1000


def average(frames: Sequence[TorqtracData]) -> TorqtracData:
    """Combine consecutive messages into one reading.

    Current and rpm jump about, so they are averaged. The motor sends range estimates
    only now and then, so the newest one is kept. Everything else is the latest value.
    """

    def newest(name: str):
        values = (getattr(f, name) for f in reversed(frames))
        return next((v for v in values if v is not None), None)

    return replace(
        frames[-1],
        current_raw=round(sum(f.current_raw for f in frames) / len(frames)),
        motor_rpm=round(sum(f.motor_rpm for f in frames) / len(frames)),
        range_nm=newest("range_nm"),
        range_minutes=newest("range_minutes"),
    )


def _estimate(data: bytes, i: int, battery_percent: int | None) -> int | None:
    """Read a range estimate. The motor flags 0 as valid when it has no estimate."""
    if battery_percent is None:
        return None
    return _u16(data, i) or (0 if battery_percent == 0 else None)


def parse_frame(frame: bytes) -> TorqtracData | None:
    """Decode a concatenated display-1 + display-2 frame. None if too short / bad CRC.

    The two notifications hold 32 bytes, so a message with two or more escaped bytes
    loses its CRC and is rejected.
    """
    raw = bytes(frame)
    frame = unescape(raw)
    if len(frame) < MIN_FRAME_LEN:
        return None
    if crc8_maxim(frame[CRC_START : CRC_START + CRC_LEN]) != frame[CRC_INDEX]:
        return None

    # Like the app, only trust the range estimates while the battery level is valid.
    battery = frame[17] if _bit(frame, 4, 1) else None
    range_raw = _estimate(frame, 24, battery) if _bit(frame, 4, 6) else None
    minutes = _estimate(frame, 26, battery) if _bit(frame, 4, 7) else None

    return TorqtracData(
        raw=raw,
        error_raw=frame[6],
        charging=_bit(frame, 3, 2),
        setup_mode=_bit(frame, 3, 3),
        gps_searching=_bit(frame, 4, 4),
        battery_percent=battery,
        voltage_raw=_u16(frame, 18),
        current_raw=_s16(frame, 20),
        motor_rpm=_u16(frame, 11),
        speed_knots=_u16(frame, 22) / 100 if _bit(frame, 4, 5) else None,
        range_nm=None if range_raw is None else range_raw / 10,
        range_minutes=minutes,
    )


class FrameAssembler:
    """The motor splits each message over two notify characteristics.

    It always sends display-1 and then display-2, so a frame is complete when
    display-2 arrives. A half whose partner is missing is dropped; holding on to it
    would pair it with the next message and corrupt every frame after that.
    """

    def __init__(self) -> None:
        self._part1: bytes | None = None

    def feed(self, char_uuid: str, data: bytes) -> bytes | None:
        uuid = str(char_uuid).lower()
        if uuid == CHAR_DISPLAY_1:
            self._part1 = bytes(data)
            return None
        if uuid != CHAR_DISPLAY_2 or self._part1 is None:
            return None
        frame = self._part1 + bytes(data)
        self._part1 = None
        return frame
