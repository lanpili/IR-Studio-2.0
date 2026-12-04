"""Index pulse patterns and verify candidates using HA's supported IR decoders."""

from hashlib import blake2s
from statistics import median

from infrared_protocols.commands.daikin_ac import DaikinAcCommand
from infrared_protocols.commands.daikin_arc import DaikinArcCommand
from infrared_protocols.commands.daikin_brc import DaikinBrcCommand
from infrared_protocols.commands.fujitsu_ac import FujitsuAcCommand
from infrared_protocols.commands.hitachi import HitachiAc344Command, HitachiAc424Command
from infrared_protocols.commands.lg_ac import LgAcCommand
from infrared_protocols.commands.mitsubishi import MitsubishiCommand
from infrared_protocols.commands.nec import NECCommand
from infrared_protocols.commands.panasonic_ac import PanasonicAcCommand
from infrared_protocols.commands.rc5 import RC5Command
from infrared_protocols.commands.rc6 import RC6Command
from infrared_protocols.commands.sony import SonyCommand
from infrared_protocols.commands.toshiba_ac import ToshibaAcPacketCommand

CLIMATE_DECODERS = (
    DaikinAcCommand,
    DaikinArcCommand,
    DaikinBrcCommand,
    MitsubishiCommand,
    PanasonicAcCommand,
    FujitsuAcCommand,
    HitachiAc344Command,
    HitachiAc424Command,
    ToshibaAcPacketCommand,
    LgAcCommand,
)
GENERAL_DECODERS = (NECCommand, SonyCommand, RC5Command, RC6Command)


def trim_idle(timings):
    """Ignore terminal silence, whose length depends on the receiver."""
    return timings[:-1] if timings and timings[-1] < -5000 else timings


def fingerprints(signal, *, climate):
    """Produce compact lookup keys tolerant of normal receiver jitter."""
    timings = trim_idle(signal["timings"])
    keys = set()
    # Some handhelds emit the same packet twice. Index the beginning as well
    # as the complete capture, then verify actual candidates before reporting.
    for length in {len(timings), 64, 128}:
        if length > len(timings) or length < 12:
            continue
        vals = timings[:length]
        unit = median([value for value in vals if 0 < value <= 1000] or [500])
        for boundary in (1.85, 2.15):
            symbols = bytes(
                0 if abs(value) < unit * boundary else 1 if abs(value) < unit * 5 else 2
                for value in vals
            )
            keys.add(
                blake2s(
                    symbols, digest_size=6, person=b"irv2ac" if climate else b"irv2ir"
                ).hexdigest()
            )
    if not climate:
        identity = decoded_identity(signal, climate=False)
        if identity:
            keys.add(
                blake2s(
                    repr(identity).encode(), digest_size=6, person=b"irv2dec"
                ).hexdigest()
            )
    return keys


def decoded_identity(signal, *, climate):
    timings = signal["timings"]
    for decoder in CLIMATE_DECODERS if climate else GENERAL_DECODERS:
        decode = getattr(decoder, "from_raw_timings", None)
        if decode is None:
            continue
        try:
            decoded = decode(timings)
        except (ValueError, IndexError, TypeError, OverflowError):
            continue
        if decoded is None:
            continue
        if hasattr(decoded, "address") and hasattr(decoded, "command") and not climate:
            return (
                decoder.__name__,
                decoded.address,
                decoded.command,
                getattr(decoded, "subfunction", None),
                getattr(decoded, "address_bits", None),
            )
        if isinstance(raw := getattr(decoded, "data", None), bytes):
            return (decoder.__name__, raw)
        return (decoder.__name__, tuple(trim_idle(decoded.get_raw_timings())))
    return None


def timing_score(reference, candidate):
    """Compare complete timings within receiver tolerances."""
    left = trim_idle(reference["timings"])
    right = trim_idle(candidate["timings"])
    if not left or not right:
        return 0
    shared = min(len(left), len(right))
    if abs(len(left) - len(right)) > max(2, int(shared * 0.06)):
        return 0
    good = sum(
        (a < 0) == (b < 0) and abs(a - b) <= max(160, abs(b) * 0.25)
        for a, b in zip(left, right)
    )
    return good / max(len(left), len(right))


def catalog_signals(profile):
    """Yield stable names and signals for power and complete climate states."""
    yield "off", profile["off"]
    for mode, fans in profile["commands"].items():
        for fan, values in fans.items():
            if profile.get("swings"):
                for swing, table in values.items():
                    for temp, signal in table.items():
                        yield f"{mode}/{fan}/{swing}/{temp}", signal
            else:
                for temp, signal in values.items():
                    yield f"{mode}/{fan}/{temp}", signal


def verify(reference, candidates, *, climate):
    identity = decoded_identity(reference, climate=climate)
    ranked = sorted(
        (
            (timing_score(reference, signal), name, signal)
            for name, signal in candidates
        ),
        key=lambda item: -item[0],
    )
    for score, name, signal in ranked[:12]:
        if score < 0.82:
            break
        if identity and decoded_identity(signal, climate=climate) == identity:
            return {"command": name, "score": 1.0, "method": "protocol"}
    if ranked and ranked[0][0] >= 0.96:
        score, name, _ = ranked[0]
        return {"command": name, "score": round(score, 3), "method": "timings"}
    return None
