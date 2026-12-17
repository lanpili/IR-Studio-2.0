"""Bounded file decoding for the import preview and legacy import API."""

import json
import re

import yaml
from infrared_protocols.commands.pronto import ProntoCommand

from .formats import flipper_blocks, flipper_signal, from_command, timings_signal
from .groups import label
from .signals import from_broadlink


def unique_fields(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"{key[:100]}: duplicate JSON key")
        result[key] = value
    return result


def frequency(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(k?hz)?", str(value).strip(), re.I)
    if not match:
        raise ValueError("invalid_frequency")
    return round(float(match[1]) * (1000 if (match[2] or "").lower() == "khz" else 1))


def decode(value, hz=38000):
    if isinstance(value, dict):
        hz = value.get(
            "frequency", value.get("carrier_frequency", value.get("modulation", hz))
        )
        value = next(
            (
                value[k]
                for k in (
                    "timings",
                    "raw",
                    "code",
                    "data",
                    "pronto",
                    "base64",
                    "signal",
                    "value",
                )
                if k in value
            ),
            None,
        )
        if isinstance(value, dict):
            return decode(value, hz)
    if isinstance(value, str):
        value = value.strip()
        compact = "".join(value.split())
        if compact.startswith(("0000", "0100")) and re.fullmatch(
            "[0-9A-Fa-f]+", compact
        ):
            if (
                len(compact) < 24
                or len(compact) % 4
                or int(compact[:4], 16) != 0
                or not int(compact[4:8], 16)
                or len(compact)
                != 16 + 8 * (int(compact[8:12], 16) + int(compact[12:16], 16))
            ):
                raise ValueError("invalid_pronto")
            return from_command(ProntoCommand(pronto_data=bytes.fromhex(compact)))
        if re.fullmatch(r"[\d+\-\s,\[\]]+", value) and ("," in value or " " in value):
            value = re.split(r"[,\s]+", value.strip("[] "))
        else:
            compact = compact.removeprefix("b64:")
            return from_broadlink(compact + "=" * (-len(compact) % 4))
    if not isinstance(value, list) or not value or len(value) > 4096:
        raise ValueError("invalid_signal")
    if any(not re.fullmatch(r"[+-]?\d+(?:us|µs)?", str(v)) for v in value):
        raise ValueError("invalid_signal")
    values = [int(str(v).removesuffix("us").removesuffix("µs")) for v in value]
    if all(v > 0 for v in values):
        values = [-v if i % 2 else v for i, v in enumerate(values)]
    return timings_signal(values, frequency(hz))


def yaml_codes(source, default):
    if any(
        isinstance(
            t, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken, yaml.tokens.TagToken)
        )
        for t in yaml.scan(source)
    ):
        raise ValueError("invalid_yaml")

    def walk(node, name):
        if isinstance(node, list):
            if node and isinstance(node[0], (int, str)):
                yield name, node
            else:
                for item in node:
                    yield from walk(item, name)
        elif isinstance(node, dict):
            name = node.get("name", name)
            if "code" in node:
                yield name, node
            else:
                for key, val in node.items():
                    if isinstance(val, (dict, list)):
                        yield from walk(
                            val,
                            name
                            if key
                            in (
                                "button",
                                "switch",
                                "then",
                                "on_press",
                                "turn_on_action",
                                "remote_transmitter.transmit_raw",
                                "raw",
                            )
                            else key,
                        )

    yield from walk(yaml.safe_load(source), default)


def preview(source, filename):
    source = source.lstrip("\ufeff \t\r\n")
    stem = filename.rsplit(".", 1)[0][:90] or "Remote"
    parts = re.split(r"[_\s]+", stem)
    brand, model, kind = "", "", "remote"
    rows = []
    hz = 38000
    if source.startswith("Filetype:"):
        fmt = "Flipper"
        items = ((block.get("name"), block) for block in flipper_blocks(source))
        if len(parts) > 1:
            brand, model = parts[0], " ".join(parts[1:])
        if re.search(r"Dyson.*HP10", source[:500] + " " + stem, re.I):
            brand, model, kind = "Dyson", "HP10", "fan"
    elif source.startswith(("{", "[")):
        doc = json.loads(source, object_pairs_hook=unique_fields)
        fmt = "IRDB JSON"
        if isinstance(doc, dict):
            brand = str(doc.get("brand") or doc.get("manufacturer") or "")
            model = str(doc.get("model") or "")
            kind = str(
                doc.get("device_type")
                or doc.get("deviceType")
                or doc.get("type")
                or kind
            )
            hz = doc.get("frequency", doc.get("carrier_frequency", hz))
            doc = doc.get("commands", doc.get("buttons", doc.get("codes", doc)))
        if isinstance(doc, dict):
            items = (
                (k, v)
                for k, v in doc.items()
                if k
                not in {
                    "brand",
                    "model",
                    "manufacturer",
                    "device_type",
                    "deviceType",
                    "carrier_frequency",
                    "format",
                    "frequency",
                    "type",
                }
            )
        elif isinstance(doc, list) and doc and isinstance(doc[0], dict):
            items = (
                (
                    (v.get("name") or v.get("function"))
                    if isinstance(v, dict)
                    else None,
                    v,
                )
                for v in doc
            )
        else:
            items = [(stem, doc)]
    elif re.search(r"(?m)^\s*(?:-\s*)?[\w. -]+:\s", source) or source.startswith("---"):
        fmt = "ESPHome RAW"
        items = yaml_codes(source, stem)
    else:
        fmt = "Pronto HEX" if source.startswith(("0000", "0100")) else "BroadLink"
        items = [(stem, source)]
    for i, (name, value) in enumerate(items, 1):
        if i > 1000:
            raise ValueError("import_too_large")
        try:
            if (
                fmt == "Flipper"
                and value.get("type") == "parsed"
                and not value.get("protocol")
            ):
                raise ValueError("missing protocol")
            signal = flipper_signal(value) if fmt == "Flipper" else decode(value, hz)
            rows.append({"name": label(name), "signal": signal.as_dict()})
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            OverflowError,
            ArithmeticError,
        ) as err:
            rows.append(
                {
                    "name": str(name or i)[:100],
                    "error": ("unsupported_protocol: " + value["protocol"][:50])
                    if str(err) == "unsupported_protocol" and fmt == "Flipper"
                    else (str(err)[:120] or "invalid_signal"),
                }
            )
    if not rows:
        raise ValueError("invalid_import")
    return dict(
        format=fmt,
        brand=brand[:100],
        model=model[:100],
        kind=kind,
        group=stem,
        rows=rows,
    )
