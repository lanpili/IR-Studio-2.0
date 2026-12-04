"""Validate and store shared commands, climate catalogs and device settings."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

from homeassistant.helpers.storage import Store

from .const import DOMAIN, MAX_IMPORT_BYTES
from .formats import smartir_decoder
from .groups import label, migrate_groups
from .signals import Signal

MODES = {"auto", "cool", "dry", "fan_only", "heat", "heat_cool"}
BUNDLED_ID = "smartir-1000"
MAX_COMMANDS = 10000
MAX_CATALOGS = 100


def read_bundled_catalog():
    return smartir_catalog(
        json.loads(
            Path(__file__).with_name("catalog").joinpath("1000.json").read_text()
        )
    )


def identifier(value):
    if not isinstance(value, str) or len(value) != 32:
        raise ValueError("invalid_id")
    if UUID(hex=value).hex != value:
        raise ValueError("invalid_id")
    return value


def temperature_key(value):
    return f"{float(value):g}"


def smartir_catalog(value):
    """Decode a SmartIR climate profile, retaining full state and swing data."""
    if not isinstance(value, dict) or value.get("temperatureUnit", "C") not in (
        "C",
        "°C",
    ):
        raise ValueError("invalid_catalog")
    decoder = smartir_decoder(value)
    try:
        commands = value["commands"]
        swings = value.get("swingModes") or []

        def decode_table(table):
            result = {}
            for temp, code in table.items():
                try:
                    result[temp] = decoder(code).as_dict()
                except (ValueError, TypeError, AttributeError, OverflowError):
                    continue
            return result

        return normalize_catalog(
            {
                "name": f"{value['manufacturer']} · {', '.join(value['supportedModels'])}"[
                    :100
                ],
                "min": value["minTemperature"],
                "max": value["maxTemperature"],
                "step": value["precision"],
                "modes": value["operationModes"],
                "fans": value["fanModes"],
                "swings": swings,
                "off": decoder(commands["off"]).as_dict(),
                "commands": {
                    mode: {
                        fan: (
                            {
                                swing: decode_table(table[swing])
                                for swing in swings
                                if isinstance(table.get(swing), dict)
                            }
                            if swings
                            else decode_table(table)
                        )
                        for fan, table in commands[mode].items()
                        if isinstance(table, dict)
                    }
                    for mode in value["operationModes"]
                    if isinstance(commands.get(mode), dict)
                },
            }
        )
    except (KeyError, TypeError, AttributeError, OverflowError) as err:
        raise ValueError("invalid_catalog") from err


def _choices(values, limit):
    if (
        not isinstance(values, list)
        or len(values) > limit
        or any(not isinstance(item, str) or not 1 <= len(item) <= 40 for item in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError("invalid_catalog")
    return values


def normalize_catalog(value):
    """Validate every stored option, retaining sparse code matrices."""
    if not isinstance(value, dict):
        raise ValueError("invalid_catalog")
    low, high, step = (value.get(key) for key in ("min", "max", "step"))
    modes = _choices(value.get("modes"), 6)
    fans = _choices(value.get("fans"), 20)
    swings = _choices(value.get("swings", []), 20)
    if (
        any(type(item) not in (int, float) for item in (low, high, step))
        or not 5 <= low <= high <= 40
        or step not in (0.5, 1, 2)
        or any(item * 2 != int(item * 2) for item in (low, high))
        or (high - low) % step
        or not modes
        or not fans
        or any(mode not in MODES for mode in modes)
    ):
        raise ValueError("invalid_catalog")
    keys = {
        temperature_key(low + i * step) for i in range(int((high - low) / step) + 1)
    }
    count = 0

    def normalize_table(table):
        nonlocal count
        if not isinstance(table, dict):
            raise ValueError("invalid_catalog")
        normalized = {}
        for temp, raw in table.items():
            try:
                key = temperature_key(temp)
            except (ValueError, TypeError, OverflowError):
                continue
            if key in keys:
                normalized[key] = Signal.from_dict(raw).as_dict()
        count += len(normalized)
        if count > 12000:
            raise ValueError("library_limit")
        return normalized

    try:
        matrix = {}
        for mode in modes:
            by_fan = {}
            source = value["commands"].get(mode, {})
            for fan in fans:
                table = source.get(fan, {})
                if swings:
                    variants = {}
                    for swing in swings:
                        if normalized := normalize_table(table.get(swing, {})):
                            variants[swing] = normalized
                    if variants:
                        by_fan[fan] = variants
                elif normalized := normalize_table(table):
                    by_fan[fan] = normalized
            if by_fan:
                matrix[mode] = by_fan
        off = Signal.from_dict(value.get("off")).as_dict()
    except (TypeError, KeyError, OverflowError, AttributeError) as err:
        raise ValueError("invalid_catalog") from err
    if not matrix:
        raise ValueError("invalid_catalog")
    result = {
        "name": label(value.get("name")),
        "min": low,
        "max": high,
        "step": step,
        "modes": list(matrix),
        "fans": [fan for fan in fans if any(fan in table for table in matrix.values())],
        "off": off,
        "commands": matrix,
    }
    if swings:
        result["swings"] = [
            swing
            for swing in swings
            if any(
                swing in variants
                for table in matrix.values()
                for variants in table.values()
            )
        ]
    return result


def import_document(source):
    """Parse Beta.2 and Beta.3 exports, or a locally uploaded SmartIR profile."""
    if len(source.encode()) > MAX_IMPORT_BYTES:
        raise ValueError("import_too_large")
    try:
        value = json.loads(source)
    except (ValueError, RecursionError) as err:
        raise ValueError("invalid_import") from err
    return normalize_document(value)


def normalize_document(value):
    """Validate decoded library data without applying the upload size limit."""
    if not isinstance(value, dict):
        raise ValueError("invalid_import")
    if "supportedController" in value:
        return {
            "groups": {},
            "commands": {},
            "catalogs": {uuid4().hex: smartir_catalog(value)},
        }
    if value.get("format") != DOMAIN or value.get("version") not in (1, 2):
        raise ValueError("invalid_import")
    commands, catalogs = value.get("commands"), value.get("catalogs")
    if not isinstance(commands, dict) or not isinstance(catalogs, dict):
        raise ValueError("invalid_import")
    if len(commands) > MAX_COMMANDS or len(catalogs) > MAX_CATALOGS:
        raise ValueError("library_limit")
    document = {
        "commands": {},
        "catalogs": {
            identifier(key): normalize_catalog(item) for key, item in catalogs.items()
        },
    }
    if value["version"] == 2:
        groups = value.get("groups")
        if not isinstance(groups, dict):
            raise ValueError("invalid_import")
        document["groups"] = {
            identifier(key): label(name) for key, name in groups.items()
        }
    for key, item in commands.items():
        if not isinstance(item, dict):
            raise ValueError("invalid_import")
        group = label(item.get("group"))
        if "groups" in document and group not in document["groups"]:
            raise ValueError("invalid_import")
        document["commands"][identifier(key)] = {
            "name": label(item.get("name")),
            "group": group,
            "signal": Signal.from_dict(item.get("signal")).as_dict(),
        }
    document = migrate_groups(document)
    sources = value.get("catalog_sources", {})
    if not isinstance(sources, dict) or any(
        key not in document["catalogs"]
        or not isinstance(source, str)
        or len(source) > 64
        for key, source in sources.items()
    ):
        raise ValueError("invalid_import")
    document["catalog_sources"] = sources
    return document


class Library:
    """Serialize writes to a single versioned Home Assistant Store."""

    def __init__(self, hass):
        self.store = Store(
            hass,
            1,
            f"{DOMAIN}.library",
            private=True,
            atomic_writes=True,
            serialize_in_event_loop=False,
        )
        self.lock = asyncio.Lock()
        self.revision = uuid4().hex
        self.data = {
            "groups": {},
            "commands": {},
            "catalogs": {},
            "catalog_sources": {},
            "virtual": {},
            "excluded": [],
        }

    async def load(self):
        if (data := await self.store.async_load()) is not None:
            self.data = migrate_groups(data)
            self.data.setdefault("catalog_sources", {})

    async def change(self, edit, *, verify=False):
        """Validate and save a complete update before exposing it to concurrent callers."""
        async with self.lock:
            updated = deepcopy(
                {key: value for key, value in self.data.items() if key != "catalogs"}
            )
            updated["catalogs"] = self.data["catalogs"].copy()
            edit(updated)
            await self.store.async_save(updated)
            if verify and await self.store.async_load() != updated:
                raise ValueError("backup_write_failed")
            self.data = updated
            self.revision = uuid4().hex
