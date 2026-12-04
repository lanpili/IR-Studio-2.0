"""Read selected IR formats using Home Assistant's infrared-protocols encoders."""

import json
from collections.abc import Iterator

from infrared_protocols.commands.nec import NECCommand
from infrared_protocols.commands.pronto import ProntoCommand
from infrared_protocols.commands.rc5 import RC5Command
from infrared_protocols.commands.rc6 import RC6Command
from infrared_protocols.commands.sony import SonyCommand

from .groups import label, name_key
from .signals import Signal, from_broadlink


def smartir_decoder(document):
    controller = document.get("supportedController")
    encoding = document.get("commandsEncoding")
    if (controller, encoding) == ("Broadlink", "Base64"):
        return from_broadlink
    if (controller, encoding) == ("Broadlink", "Pronto"):
        return lambda value: from_command(
            ProntoCommand(pronto_data=bytes.fromhex(value))
        )
    if (controller, encoding) in {("ESPHome", "Raw"), ("LOOKin", "Raw")}:
        return raw_smartir
    raise ValueError("invalid_catalog")


def raw_smartir(value):
    if isinstance(value, str):
        if value.strip().startswith("["):
            value = json.loads(value)
        else:
            value = [int(item) for item in value.replace(",", " ").split()]
    if isinstance(value, list) and value and type(value[0]) is int and value[0] < 0:
        value = value[1:]
    return timings_signal(value)


def timings_signal(values, modulation=38000, repeat_count=0):
    if (
        isinstance(values, list)
        and len(values) > 1
        and type(values[-1]) is int
        and values[-1] < -65535
    ):
        values = values[:-1]
    return Signal(values, modulation, repeat_count)


def from_command(command):
    return timings_signal(
        command.get_raw_timings(), command.modulation, command.repeat_count
    )


def smartir_commands(document):
    decoder = smartir_decoder(document)
    names = set()
    result = {}

    def visit(node, prefix=()):
        if isinstance(node, dict) and len(prefix) < 6:
            for name, value in node.items():
                yield from visit(value, (*prefix, name))
        elif prefix:
            try:
                yield label(" ".join(prefix)), decoder(node).as_dict()
            except (
                ValueError,
                AttributeError,
                TypeError,
                OverflowError,
                RecursionError,
            ):
                pass

    for name, signal in visit(document.get("commands")):
        if name_key(name) not in names:
            names.add(name_key(name))
            result[name] = signal
    if not result:
        raise ValueError("invalid_catalog")
    return result


def flipper_blocks(source: str) -> Iterator[dict[str, str]]:
    header = {}
    block = {}
    for line in source.splitlines():
        if line.lstrip().startswith("#"):
            if block:
                yield block
                block = {}
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        if key.strip() == "Filetype":
            header[key.strip()] = value.strip()
        elif key.strip() != "Version" and header.get("Filetype") == "IR signals file":
            name = key.strip()
            if name == "name" and block:
                yield block
                block = {}
            block[name] = value.strip()
    if block:
        yield block


def flipper_signal(block):
    if block["type"] == "raw":
        durations = [int(item) for item in block["data"].split()]
        timings = [
            (-value if index % 2 else value) for index, value in enumerate(durations)
        ]
        return timings_signal(timings, int(block["frequency"]))
    if block["type"] != "parsed":
        raise ValueError("invalid_signal")
    protocol = block["protocol"].casefold()
    address = int.from_bytes(bytes.fromhex(block["address"]), "little")
    command = int.from_bytes(bytes.fromhex(block["command"]), "little")
    if protocol in {"nec", "necext"}:
        # Extended addresses with a zero high byte still use two address bytes.
        if protocol == "necext" and address <= 255:
            return from_command(
                NECCommand(address=address, command=command, subfunction=command ^ 255)
            )
        return from_command(NECCommand(address=address, command=command))
    if protocol in {"rc5", "rc5x"}:
        return from_command(RC5Command(address=address, command=command))
    if protocol == "rc6":
        return from_command(RC6Command(address=address, command=command))
    if protocol in {"sirc", "sirc15", "sirc20"}:
        width = {"sirc": 5, "sirc15": 8, "sirc20": 13}[protocol]
        return from_command(
            SonyCommand(address=address, address_bits=width, command=command)
        )
    raise ValueError("unsupported_protocol")


def flipper_commands(source):
    result = {}
    names = set()
    for block in flipper_blocks(source):
        try:
            name = label(block["name"])
            signal = flipper_signal(block)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        if name_key(name) not in names:
            names.add(name_key(name))
            result[name] = signal.as_dict()
    if not result:
        raise ValueError("invalid_catalog")
    return result
