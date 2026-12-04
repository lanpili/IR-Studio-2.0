"""Build metadata and signal fingerprint indexes from vetted upstream snapshots."""

import argparse
import gzip
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from custom_components.ir_studio_v2.formats import flipper_commands, smartir_commands
from custom_components.ir_studio_v2.library import smartir_catalog
from custom_components.ir_studio_v2.matching import catalog_signals, fingerprints

SMARTIR_KINDS = {"fan": "fan", "light": "light"}
FLIPPER_KINDS = {
    "TVs": "tv",
    "Fans": "fan",
    "Projectors": "projector",
    "LED_Lighting": "light",
    "Audio_and_Video_Receivers": "audio",
    "SoundBars": "audio",
    "Speakers": "audio",
    "Cable_Boxes": "set_top_box",
    "DVB-T": "set_top_box",
    "Streaming_Devices": "set_top_box",
    "TV_Tuner": "set_top_box",
    "ACs": None,
}


def smartir_kind(folder, model):
    if folder == "climate":
        return folder
    if folder != "media_player":
        return SMARTIR_KINDS[folder]
    if any(word in model for word in ("projector", "optoma", "epson")):
        return "projector"
    if any(
        word in model
        for word in (
            "amplif",
            "soundbar",
            "receiver",
            "yamaha",
            "denon",
            "audio",
            "jbl",
            "marantz",
            "onkyo",
            "speaker",
        )
    ):
        return "audio"
    if any(
        word in model for word in ("set-top", "set top", "pace", "sky", "box", "tuner")
    ):
        return "set_top_box"
    return "tv"


def rows(smartir, flipper, excluded, prelicense_hashes):
    for path in sorted((smartir / "codes").glob("*/*.json")):
        if not path.stem.isdecimal():
            continue
        folder = path.parent.name
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            brand = raw["manufacturer"].strip()
            models = [
                item.strip()
                for item in raw["supportedModels"]
                if isinstance(item, str) and item.strip()
            ]
            if not brand or not models:
                continue
            kind = smartir_kind(folder, " ".join((brand, *models)).casefold())
            signals = (
                catalog_signals(smartir_catalog(raw))
                if kind == "climate"
                else smartir_commands(raw).items()
            )
            # Trigger parser and iterator errors before yielding the row.
            signals = list(signals)
        except (TypeError, AttributeError, ValueError, KeyError, OverflowError):
            continue
        remote = raw.get("remote_model")
        yield (
            f"smartir:{folder}:{path.stem}",
            {
                "brand": brand,
                "models": models,
                "kind": kind,
                "remote": remote if isinstance(remote, str) else "",
                "source": "smartir",
                "path": path.relative_to(smartir).as_posix(),
                "count": len(signals),
            },
            signals,
        )

    for path in sorted(flipper.rglob("*.ir")):
        relative = path.relative_to(flipper)
        components = relative.parts
        if len(components) < 3 or components[0].startswith((".", "_")):
            continue
        if relative.as_posix() in excluded or not FLIPPER_KINDS.get(
            components[0], "other"
        ):
            continue
        raw = path.read_bytes()
        if sha256(raw).hexdigest() in prelicense_hashes or len(raw) > 3_000_000:
            continue
        try:
            signals = flipper_commands(raw.decode("utf-8-sig"))
        except ValueError:
            continue
        kind = FLIPPER_KINDS.get(components[0], "other")
        name = path.stem.replace("_", " ")
        if any(
            word in name.casefold()
            for word in ("window shade", "roller blind", "curtain remote")
        ):
            kind = "cover"
        yield (
            "flipper:" + sha256(relative.as_posix().encode()).hexdigest()[:16],
            {
                "brand": components[1].replace("_", " "),
                "models": [name],
                "kind": kind,
                "remote": name,
                "source": "flipper",
                "path": relative.as_posix(),
                "count": len(signals),
            },
            list(signals.items()),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("smartir", type=Path)
    parser.add_argument("flipper", type=Path)
    parser.add_argument(
        "flipper_prelicense", type=Path, help="JSON map of pre-CC0 path to SHA-256"
    )
    parser.add_argument("smartir_rev")
    parser.add_argument("flipper_rev")
    parser.add_argument(
        "--output", type=Path, default=Path("custom_components/ir_studio_v2/catalog")
    )
    args = parser.parse_args()
    exclusion = json.loads(args.flipper_prelicense.read_bytes())
    metadata = {
        "revisions": {"smartir": args.smartir_rev, "flipper": args.flipper_rev},
        "profiles": {},
    }
    tables = {"climate": defaultdict(list), "general": defaultdict(list)}
    for key, row, signals in rows(
        args.smartir, args.flipper, exclusion, set(exclusion.values())
    ):
        climate = row["kind"] == "climate"
        table = tables["climate" if climate else "general"]
        metadata["profiles"][key] = row
        keys = set()
        for _, signal in signals:
            keys |= fingerprints(signal, climate=climate)
        for pattern in keys:
            table[pattern].append(key)
    settings = {"ensure_ascii": False, "separators": (",", ":"), "sort_keys": True}
    (args.output / "profiles.json").write_text(
        json.dumps(metadata, **settings) + "\n", encoding="utf-8"
    )
    (args.output / "matches.json.gz").write_bytes(
        gzip.compress(
            json.dumps(tables, **settings).encode("utf-8"), compresslevel=9, mtime=0
        )
    )
    print(
        f"{len(metadata['profiles'])} profiles; {len(tables['climate'])} climate and {len(tables['general'])} general fingerprints"
    )


if __name__ == "__main__":
    main()
