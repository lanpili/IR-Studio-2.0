"""Normalize signals to signed microsecond timings for HA Infrared."""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from struct import iter_unpack, pack

from homeassistant.components.infrared import InfraredCommand

MAX_TIMINGS = 4096
DEFAULT_MODULATION = 38000


class Signal(InfraredCommand):
    """An IR command with explicit, alternating pulse and space lengths."""

    def __init__(self, timings, modulation=DEFAULT_MODULATION, repeat_count=0):
        if (
            type(modulation) is not int
            or not 30000 < modulation <= 60000
            or not isinstance(timings, list)
            or not 1 <= len(timings) <= MAX_TIMINGS
            or any(
                type(value) is not int
                or not 0 < value * (-1 if index % 2 else 1) <= 65535
                for index, value in enumerate(timings)
            )
            or type(repeat_count) is not int
            or not 0 <= repeat_count <= 8
        ):
            raise ValueError("invalid_signal")
        super().__init__(modulation=modulation, repeat_count=repeat_count)
        self._timings = timings.copy()
        self.delivery = None

    def get_raw_timings(self):
        return self._timings.copy()

    def as_dict(self):
        return {
            "timings": self.get_raw_timings(),
            "modulation": self.modulation,
            "repeat_count": self.repeat_count,
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError("invalid_signal")
        return cls(
            value.get("timings"),
            DEFAULT_MODULATION
            if value.get("modulation") is None
            else value["modulation"],
            value.get("repeat_count", 0),
        )


def _base64(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 4 * MAX_TIMINGS:
        raise ValueError("invalid_signal")
    try:
        return b64decode(value, validate=True)
    except (Base64Error, ValueError) as err:
        raise ValueError("invalid_signal") from err


def _alternate(durations):
    return [(-value if index % 2 else value) for index, value in enumerate(durations)]


def from_tuya(value):
    """Decode the bounded FastLZ stream in a Zigbee2MQTT learned code."""
    data = iter(_base64(value))
    result = bytearray()
    try:
        for header in data:
            length = header >> 5
            if length == 0:
                for _ in range(header + 1):
                    result.append(next(data))
            else:
                if length == 7:
                    while (extension := next(data)) == 255:
                        length += extension
                        if length > 2 * MAX_TIMINGS:
                            raise ValueError("invalid_signal")
                    length += extension
                length += 2
                distance = ((header & 31) << 8) + next(data) + 1
                if distance > len(result) or len(result) + length > 2 * MAX_TIMINGS:
                    raise ValueError("invalid_signal")
                for _ in range(length):
                    result.append(result[-distance])
            if len(result) > 2 * MAX_TIMINGS:
                raise ValueError("invalid_signal")
    except StopIteration as err:
        raise ValueError("invalid_signal") from err
    if len(result) % 2:
        raise ValueError("invalid_signal")
    return Signal(_alternate(value for (value,) in iter_unpack("<H", result)))


def to_tuya(signal):
    """Encode IR timings for legacy Zigbee2MQTT converters."""
    timings = signal.get_raw_timings()
    if signal.modulation != DEFAULT_MODULATION:
        raise ValueError("legacy_frequency")
    if signal.repeat_count:
        gap = [] if len(timings) % 2 == 0 else [-40000]
        timings = (timings + gap) * signal.repeat_count + timings
    if len(timings) > MAX_TIMINGS:
        raise ValueError("invalid_signal")
    raw = pack(f"<{len(timings)}H", *map(abs, timings))
    chunks = [raw[start : start + 32] for start in range(0, len(raw), 32)]
    return b64encode(
        b"".join(bytes([len(chunk) - 1]) + chunk for chunk in chunks)
    ).decode()


def from_broadlink(value):
    """Read the Broadlink IR packet format used by SmartIR."""
    raw = _base64(value)
    if len(raw) < 7 or raw[0] != 0x26:
        raise ValueError("invalid_broadlink")
    length = int.from_bytes(raw[2:4], "little")
    if length < 3 or length + 4 > len(raw):
        raise ValueError("invalid_broadlink")
    packet = raw[4 : 4 + length]
    end_marker = b"\x00\x0d\x05"
    data = memoryview(packet.removesuffix(end_marker))
    durations = []
    index = 0
    while index < len(data):
        ticks = data[index]
        index += 1
        if not ticks:
            if index + 2 > len(data):
                raise ValueError("invalid_broadlink")
            ticks = int.from_bytes(data[index : index + 2], "big")
            index += 2
        durations.append(round(ticks * 8192 / 269))
    return Signal(_alternate(durations), repeat_count=raw[1])
