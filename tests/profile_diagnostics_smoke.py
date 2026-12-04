"""Check detailed catalog failure statuses and session cache without network."""

import asyncio
from pathlib import Path

from catalog_smoke import Executor
from homeassistant.exceptions import HomeAssistantError

from custom_components.ir_studio_v2.matching import catalog_signals
from custom_components.ir_studio_v2.profiles import Profiles

KEY = "smartir:climate:1000"


async def run():
    profiles = Profiles(Executor())
    data = await profiles.load(matching=True)
    row = data["profiles"][KEY]
    upstream = (Path("/smartir") / row["path"]).read_text(encoding="utf-8")
    count = 0

    async def request(_):
        nonlocal count
        count += 1
        return upstream

    profiles._request = request
    _, saved = await profiles.download(KEY)
    _, cached = await profiles.download(KEY)
    assert count == 1 and saved is cached
    sample = dict(catalog_signals(saved))["cool/low/21"]

    async def offline(_):
        raise HomeAssistantError("catalog_download_failed")

    profiles._request = offline
    report = await profiles.match([sample], climate=True, local={}, detailed=True)
    assert report["matches"] and KEY in {item["id"] for item in report["matches"]}
    assert report["status"] in {"match_found", "match_download_failed"}
    profiles.cache.clear()
    report = await profiles.match([sample], climate=True, local={}, detailed=True)
    assert report["status"] == "match_download_failed" and report["failed"] > 0
    report = await profiles.match(
        [{"timings": [500, -500] * 4}], climate=True, local={}, detailed=True
    )
    assert report["status"] == "match_incomplete"
    report = await profiles.match(
        [{"timings": [120, -255] * 9}], climate=True, local={}, detailed=True
    )
    assert report["status"] == "match_no_match" and not report["matches"]
    print(
        "PASS cached profile reuse, unreachable downloads, short capture and verified no-match statuses"
    )


if __name__ == "__main__":
    asyncio.run(run())
