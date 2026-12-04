"""Offline catalog matching and Beta.2 migration against HA's real IR protocol package."""

import argparse
import asyncio
import json
from pathlib import Path

from custom_components.ir_studio_v2.groups import migrate_groups
from custom_components.ir_studio_v2.matching import catalog_signals, verify
from custom_components.ir_studio_v2.profiles import Profiles


class Executor:
    async def async_add_executor_job(self, function, *args):
        return await asyncio.to_thread(function, *args)


async def run(smartir, flipper):
    profiles = Profiles(Executor())
    index = await profiles.load(matching=True)
    assert len(index["profiles"]) > 400
    assert len((await profiles.search("ダイキン", "climate"))["profiles"]) >= 20
    assert (await profiles.search("panasonic", "climate"))["total"] >= 10

    async def download(key, *, refresh=False):
        row = index["profiles"][key]
        source = smartir if row["source"] == "smartir" else flipper
        return profiles.public(key, row), profiles.parse(
            row, (source / row["path"]).read_text(encoding="utf-8-sig")
        )

    profiles.download = download
    key = "smartir:climate:1000"
    _, profile = await profiles.download(key)
    options = dict(catalog_signals(profile))
    captures = [options["cool/low/21"], options["heat/high/27"]]
    jittered = [
        {
            **signal,
            "timings": [
                round(value * (1.04 if index % 3 else 0.96))
                for index, value in enumerate(signal["timings"])
            ],
        }
        for signal in captures
    ]
    for signal in jittered:
        assert verify(signal, list(options.items()), climate=True)
    result = await profiles.match(jittered, climate=True, local={key: profile})
    assert key in {candidate["id"] for candidate in result}, result
    assert all(len(candidate["matches"]) == 2 for candidate in result)

    swing = next(
        value
        for item_id, row in index["profiles"].items()
        if row["kind"] == "climate"
        and row["source"] == "smartir"
        and (raw := json.loads((smartir / row["path"]).read_text(encoding="utf-8")))[
            "manufacturer"
        ]
        == "Mitsubishi Electric"
        and raw.get("swingModes")
        and (value := (item_id, raw))
    )
    swing_profile = (await profiles.download(swing[0]))[1]
    assert len(swing_profile["swings"]) > 1
    assert any(name.count("/") == 3 for name, _ in catalog_signals(swing_profile))

    flipper_key = next(
        key
        for key, row in index["profiles"].items()
        if row["source"] == "flipper" and row["kind"] == "tv"
    )
    remote = (await profiles.download(flipper_key))[1]
    remote_matches = await profiles.match(
        list(remote.values())[:1], climate=False, local={}
    )
    assert flipper_key in {item["id"] for item in remote_matches}, remote_matches
    print(
        "PASS searchable upstream catalogs, swing matrices, jittered multi-capture climate and general matching"
    )

    signal = options["off"]
    original = {
        "commands": {
            "a": {"group": "Living", "name": "Power", "signal": signal},
            "b": {"group": "Living", "name": "Power", "signal": signal},
            "c": {"group": "living", "name": "Power", "signal": signal},
        },
        "catalogs": {},
        "virtual": {"device": {"actions": {"on": "b"}}},
        "excluded": [],
    }
    updated = migrate_groups(original)
    assert set(updated["commands"]) == {"a", "b", "c"}
    assert updated["commands"]["a"]["group"] == updated["commands"]["b"]["group"]
    assert updated["commands"]["a"]["group"] != updated["commands"]["c"]["group"]
    assert updated["commands"]["a"]["name"] == "Power"
    assert updated["commands"]["b"]["name"] == "Power (2)"
    assert updated["virtual"]["device"]["actions"]["on"] == "b"
    assert migrate_groups(updated) == updated
    print(
        "PASS Beta.2 migration preserves IDs, groups, duplicates and entity references"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("smartir", type=Path)
    parser.add_argument("flipper", type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.smartir, args.flipper))
