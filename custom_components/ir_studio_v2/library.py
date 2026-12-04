"""Validate and store shared commands, climate catalogs and device settings."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

from homeassistant.helpers.storage import Store

from .const import DOMAIN, MAX_IMPORT_BYTES
from .signals import Signal, from_broadlink

MODES = {"auto", "cool", "dry", "fan_only", "heat", "heat_cool"}
BUNDLED_ID = "smartir-1000"
MAX_COMMANDS = 500
MAX_CATALOGS = 25


def read_bundled_catalog():
    return smartir_catalog(
        json.loads(
            Path(__file__).with_name("catalog").joinpath("1000.json").read_text()
        )
    )


def label(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 100:
        raise ValueError("invalid_name")
    return value.strip()


def identifier(value):
    if not isinstance(value, str) or len(value) != 32:
        raise ValueError("invalid_id")
    if UUID(hex=value).hex != value:
        raise ValueError("invalid_id")
    return value


def temperature_key(value):
    return f"{float(value):g}"


def smartir_catalog(value):
    """Decode a complete SmartIR Broadlink climate profile."""
    if (
        not isinstance(value, dict)
        or value.get("commandsEncoding") != "Base64"
        or value.get("supportedController") != "Broadlink"
    ):
        raise ValueError("invalid_catalog")
    try:
        commands = value["commands"]
        return normalize_catalog(
            {
                "name": f"{value['manufacturer']} · {', '.join(value['supportedModels'])}",
                "min": value["minTemperature"],
                "max": value["maxTemperature"],
                "step": value["precision"],
                "modes": value["operationModes"],
                "fans": value["fanModes"],
                "off": from_broadlink(commands["off"]).as_dict(),
                "commands": {
                    mode: {
                        fan: {
                            temp: from_broadlink(code).as_dict()
                            for temp, code in table.items()
                        }
                        for fan, table in commands[mode].items()
                    }
                    for mode in value["operationModes"]
                },
            }
        )
    except (KeyError, TypeError, AttributeError, OverflowError) as err:
        raise ValueError("invalid_catalog") from err


def normalize_catalog(value):
    """Accept a dense climate profile with an explicit code for every supported state."""
    if not isinstance(value, dict):
        raise ValueError("invalid_catalog")
    low, high, step = (value.get(key) for key in ("min", "max", "step"))
    modes, fans = value.get("modes"), value.get("fans")
    if (
        any(type(item) not in (int, float) for item in (low, high, step))
        or not 5 <= low < high <= 40
        or step not in (0.5, 1, 2)
        or any(item * 2 != int(item * 2) for item in (low, high))
        or (high - low) % step
        or not isinstance(modes, list)
        or not 1 <= len(modes) <= 6
        or any(not isinstance(mode, str) or mode not in MODES for mode in modes)
        or len(modes) != len(set(modes))
        or not isinstance(fans, list)
        or not 1 <= len(fans) <= 12
        or any(not isinstance(fan, str) or not 1 <= len(fan) <= 32 for fan in fans)
        or len(fans) != len(set(fans))
        or (int((high - low) / step) + 1) * len(fans) * len(modes) > 1000
    ):
        raise ValueError("invalid_catalog")
    keys = [
        temperature_key(low + i * step) for i in range(int((high - low) / step) + 1)
    ]
    try:
        matrix = {}
        for mode in modes:
            matrix[mode] = {}
            for fan in fans:
                source = value["commands"][mode][fan]
                if not isinstance(source, dict):
                    raise ValueError("invalid_catalog")
                table = {
                    temperature_key(temp): signal for temp, signal in source.items()
                }
                matrix[mode][fan] = {
                    temp: Signal.from_dict(table[temp]).as_dict() for temp in keys
                }
        off = Signal.from_dict(value.get("off")).as_dict()
    except (TypeError, KeyError, OverflowError) as err:
        raise ValueError("invalid_catalog") from err
    return {
        "name": label(value.get("name")),
        "min": low,
        "max": high,
        "step": step,
        "modes": modes,
        "fans": fans,
        "off": off,
        "commands": matrix,
    }


def import_document(source):
    """Parse an export or a SmartIR climate file from local upload."""
    if len(source.encode()) > MAX_IMPORT_BYTES:
        raise ValueError("import_too_large")
    try:
        value = json.loads(source)
    except (ValueError, RecursionError) as err:
        raise ValueError("invalid_import") from err
    if not isinstance(value, dict):
        raise ValueError("invalid_import")
    if "supportedController" in value:
        return {}, {uuid4().hex: smartir_catalog(value)}
    if value.get("format") != DOMAIN or value.get("version") != 1:
        raise ValueError("invalid_import")
    commands, catalogs = value.get("commands"), value.get("catalogs")
    if not isinstance(commands, dict) or not isinstance(catalogs, dict):
        raise ValueError("invalid_import")
    if len(commands) > MAX_COMMANDS or len(catalogs) > MAX_CATALOGS:
        raise ValueError("library_limit")
    normalized = {}
    for key, item in commands.items():
        if not isinstance(item, dict):
            raise ValueError("invalid_import")
        normalized[identifier(key)] = {
            "name": label(item.get("name")),
            "group": label(item.get("group")),
            "signal": Signal.from_dict(item.get("signal")).as_dict(),
        }
    return normalized, {
        identifier(key): normalize_catalog(item) for key, item in catalogs.items()
    }


class Library:
    """Serialize writes to a single versioned Home Assistant Store."""

    def __init__(self, hass):
        self.store = Store(
            hass, 1, f"{DOMAIN}.library", private=True, atomic_writes=True
        )
        self.lock = asyncio.Lock()
        self.data = {"commands": {}, "catalogs": {}, "virtual": {}, "excluded": []}

    async def load(self):
        if (data := await self.store.async_load()) is not None:
            self.data = data

    async def change(self, edit):
        """Validate and save a complete update before exposing it to concurrent callers."""
        async with self.lock:
            updated = deepcopy(self.data)
            edit(updated)
            await self.store.async_save(updated)
            self.data = updated
