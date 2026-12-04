"""Search and download curated, licensed catalog profiles on demand."""

import asyncio
import gzip
import json
from collections import Counter, OrderedDict
from pathlib import Path
from time import monotonic
from urllib.parse import quote

from aiohttp import ClientError, ClientTimeout
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .formats import flipper_commands, smartir_commands
from .groups import name_key
from .library import smartir_catalog
from .matching import catalog_signals, fingerprints, verify

DATA = Path(__file__).with_name("catalog")
MAX_PROFILE_BYTES = 3_000_000
CACHE_ENTRIES = 16
CACHE_SECONDS = 300
SOURCE_REPOS = {"smartir": "smartHomeHub/SmartIR", "flipper": "Lucaslhm/Flipper-IRDB"}
ALIASES = {
    "daikin": "大金 ダイキン",
    "mitsubishi electric": "三菱电机 三菱電機 霧ヶ峰",
    "mitsubishi heavy": "三菱重工 ビーバー",
    "panasonic": "松下 パナソニック",
    "hitachi": "日立 白くまくん",
    "toshiba": "东芝 東芝 大清快",
    "fujitsu": "富士通 ノクリア",
    "sharp": "夏普 シャープ",
    "tv": "电视 電視 テレビ",
    "fan": "风扇 風扇 扇風機",
    "light": "照明 灯",
    "audio": "音响 音響 功放",
    "projector": "投影仪 プロジェクター",
    "set_top_box": "机顶盒 チューナー",
    "cover": "窗帘 カーテン",
}


class Profiles:
    """Keep downloadable data out of startup and imported profiles in the HA Store."""

    def __init__(self, hass):
        self.hass = hass
        self.lock = asyncio.Lock()
        self.data = None
        self.index = None
        self.cache = OrderedDict()

    async def load(self, *, matching=False):
        async with self.lock:
            if self.data is None:
                self.data = await self.hass.async_add_executor_job(
                    lambda: json.loads(
                        (DATA / "profiles.json").read_text(encoding="utf-8")
                    )
                )
            if matching and self.index is None:
                self.index = await self.hass.async_add_executor_job(
                    lambda: json.loads(
                        gzip.decompress((DATA / "matches.json.gz").read_bytes())
                    )
                )
        return self.data

    async def search(self, query="", kind="", offset=0):
        data = await self.load()
        words = name_key(query).split()
        rows = []
        for key, row in data["profiles"].items():
            if kind == "general":
                if row["kind"] == "climate":
                    continue
            elif kind and row["kind"] != kind:
                continue
            brand = name_key(row["brand"])
            fields = " ".join(
                [
                    key,
                    row["brand"],
                    row["kind"],
                    row.get("remote", ""),
                    *row["models"],
                    ALIASES.get(brand, ""),
                    ALIASES.get(row["kind"], ""),
                ]
            )
            if all(word in name_key(fields) for word in words):
                rows.append(self.public(key, row))
        rows.sort(
            key=lambda item: (
                name_key(item["brand"]),
                name_key(item["models"][0]),
                item["id"],
            )
        )
        return {"profiles": rows[offset : offset + 35], "total": len(rows)}

    @staticmethod
    def public(key, row):
        return {field: value for field, value in row.items() if field != "path"} | {
            "id": key
        }

    async def _request(self, url):
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                url, timeout=ClientTimeout(total=12), allow_redirects=False
            ) as response:
                if response.status != 200:
                    raise HomeAssistantError("catalog_download_failed")
                data = bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    data.extend(chunk)
                    if len(data) > MAX_PROFILE_BYTES:
                        raise HomeAssistantError("import_too_large")
                return data.decode("utf-8-sig")
        except (ClientError, TimeoutError, UnicodeError) as err:
            raise HomeAssistantError("catalog_download_failed") from err

    async def download(self, key, *, refresh=False):
        index = await self.load()
        if (row := index["profiles"].get(key)) is None:
            raise ValueError("invalid_catalog")
        cached = self.cache.get(key)
        if not refresh and cached and cached[0] > monotonic():
            self.cache.move_to_end(key)
            return self.public(key, row), cached[1]
        source = row["source"]
        revision = index["revisions"][source]
        base = f"https://raw.githubusercontent.com/{SOURCE_REPOS[source]}"
        if refresh and source == "smartir":
            expected = await self.hass.async_add_executor_job(
                lambda: (DATA / "LICENSE-SmartIR").read_text(encoding="utf-8").strip()
            )
            if (await self._request(f"{base}/master/LICENSE")).strip() != expected:
                raise ValueError("catalog_license_changed")
            revision = "master"
        source_text = await self._request(
            f"{base}/{revision}/{quote(row['path'], safe='/')}"
        )
        try:
            result = await self.hass.async_add_executor_job(
                self.parse, row, source_text
            )
        except (TypeError, ValueError, RecursionError, OverflowError) as err:
            raise ValueError("invalid_catalog") from err
        self.cache[key] = (monotonic() + CACHE_SECONDS, result)
        self.cache.move_to_end(key)
        while len(self.cache) > CACHE_ENTRIES:
            self.cache.popitem(last=False)
        return self.public(key, row), result

    @staticmethod
    def parse(row, source_text):
        if row["source"] == "flipper":
            return flipper_commands(source_text)
        document = json.loads(source_text)
        if not isinstance(document, dict) or name_key(
            str(document.get("manufacturer"))
        ) != name_key(row["brand"]):
            raise ValueError("invalid_catalog")
        return (
            smartir_catalog(document)
            if row["kind"] == "climate"
            else smartir_commands(document)
        )

    async def match(self, captures, *, climate, local, detailed=False):
        incomplete = any(len(capture["timings"]) < 12 for capture in captures)
        if incomplete and detailed:
            return {"status": "match_incomplete", "matches": [], "failed": 0}
        index = await self.load(matching=True)
        tables = self.index["climate" if climate else "general"]
        maps = []
        for capture in captures:
            scores = Counter()
            for key in fingerprints(capture, climate=climate):
                scores.update(tables.get(key, ()))
            maps.append(scores)
        eligible = set.intersection(*(set(scores) for scores in maps))
        ranked = sorted(
            eligible, key=lambda key: (-sum(score[key] for score in maps), key)
        )[:16]
        semaphore = asyncio.Semaphore(4)

        async def candidate(key):
            row = index["profiles"][key]
            try:
                if key in local:
                    profile = local[key]
                else:
                    async with semaphore:
                        _, profile = await self.download(key)
                candidates = list(
                    catalog_signals(profile) if climate else profile.items()
                )
                results = await self.hass.async_add_executor_job(
                    lambda: [
                        verify(capture, candidates, climate=climate)
                        for capture in captures
                    ]
                )
                if all(results):
                    return {**self.public(key, row), "matches": results}
            except HomeAssistantError:
                return "download"
            except ValueError:
                return "invalid"
            return None

        checked = await asyncio.gather(*(candidate(key) for key in ranked))
        results = sorted(
            (item for item in checked if isinstance(item, dict)),
            key=lambda item: (
                -sum(match["score"] for match in item["matches"]),
                item["id"],
            ),
        )[:8]

        if not detailed:
            return results
        failed = checked.count("download")
        invalid = checked.count("invalid")
        if failed:
            status = "match_download_failed"
        elif invalid:
            status = "match_profile_invalid"
        elif results:
            status = "match_found"
        else:
            status = "match_no_match"
        return {"status": status, "matches": results, "failed": failed + invalid}
