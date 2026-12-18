"""Pair a protocol-level HomeKit controller to the isolated HA fixture after core_smoke."""

import asyncio
import os
import re

import aiohttp
from aiohomekit.characteristic_cache import CharacteristicCacheMemory
from aiohomekit.controller.ip.controller import IpController
from aiohomekit.controller.ip.discovery import IpDiscovery
from aiohomekit.zeroconf import HomeKitService
from core_smoke import API, LEGACY, NATIVE
from zeroconf.asyncio import AsyncZeroconf

BASE = os.environ.get("IR_TEST_HA", "http://127.0.0.1:8123")


def service_type(item):
    return item["type"].split("-")[0].lstrip("0").upper()


async def run():
    token = os.environ["IR_TEST_TOKEN"]
    async with aiohttp.ClientSession(
        headers={"Authorization": f"Bearer {token}"}
    ) as session:
        async with session.get(BASE + "/api/config") as response:
            config = await response.json()
            assert config["version"] == "2026.12.0"
            assert config["location_name"] == "IR Studio 2.0 test"
        index = BASE + "/api/config/config_entries/entry"
        async with session.get(index, params={"domain": "homekit"}) as response:
            previous = await response.json()
        for entry in previous:
            async with session.delete(index + "/" + entry["entry_id"]) as response:
                assert response.status == 200
        endpoint = BASE + "/api/config/config_entries/flow"
        async with session.post(endpoint, json={"handler": "homekit"}) as response:
            flow = await response.json()
        for data in ({"include_domains": ["climate", "cover", "switch"]}, {}):
            async with session.post(
                endpoint + "/" + flow["flow_id"], json=data
            ) as response:
                flow = await response.json()
        assert flow["type"] == "create_entry", flow.get("type")
        entry = flow["result"]["entry_id"]
        async with session.ws_connect(BASE + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            api = API(ws)
            await api.service("cover", "close_cover", entity_id="cover.smoke_curtain")
            await api.service("climate", "turn_off", entity_id="climate.smoke_ac")
            await api.call("mqtt/subscribe", topic="test/#")
            await api.call("mqtt/subscribe", topic="test-first-z2m/#")
            await asyncio.sleep(1.5)
            notes = await api.wait(
                lambda: api.call("persistent_notification/get"),
                lambda items: any(item["notification_id"] == entry for item in items),
            )
            message = next(
                item["message"] for item in notes if item["notification_id"] == entry
            )
            pin = re.search(r"\b\d{3}-\d{2}-\d{3}\b", message).group()
            async with session.get(
                BASE + "/api/diagnostics/config_entry/" + entry
            ) as response:
                assert response.status == 200
                result = (await response.json(content_type=None))["data"]
            assert result["status"] == 1
            accessories = {
                item["entity_id"]: item["aid"] for item in result["bridge"].values()
            }
            curtain_aid = accessories["cover.smoke_curtain"]
            climate_aid = accessories["climate.smoke_ac"]
            ip = "127.0.0.1"
            description = HomeKitService(
                name="IR Studio Test Bridge",
                id=result["pairing_id"].lower(),
                model="Home Assistant",
                feature_flags=0,
                status_flags=1,
                config_num=result["config_version"],
                state_num=1,
                category=2,
                protocol_version="1.1",
                type="_hap._tcp.local.",
                address=ip,
                addresses=[ip],
                port=result["config-entry"]["data"]["port"],
            )
            async with AsyncZeroconf() as zeroconf:
                controller = IpController(CharacteristicCacheMemory(), zeroconf)
                discovery = IpDiscovery(controller, description)
                finish = await asyncio.wait_for(
                    discovery.async_start_pairing("ir-smoke"), 12
                )
                pairing = await asyncio.wait_for(finish(pin), 12)
                items = {
                    item["aid"]: item["services"]
                    for item in await pairing.list_accessories_and_characteristics()
                }
                cover = next(
                    item for item in items[curtain_aid] if service_type(item) == "8C"
                )
                climate = next(
                    item
                    for item in items[climate_aid]
                    if service_type(item) in {"4A", "BC"}
                )
                position = next(
                    item["iid"]
                    for item in cover["characteristics"]
                    if service_type(item) == "7C"
                )
                changes = [(curtain_aid, position, 100)]
                if service_type(climate) == "4A":
                    mode = next(
                        item["iid"]
                        for item in climate["characteristics"]
                        if service_type(item) == "33"
                    )
                    changes.append((climate_aid, mode, 2))
                else:
                    active = next(
                        item["iid"]
                        for item in climate["characteristics"]
                        if service_type(item) == "B0"
                    )
                    changes.append((climate_aid, active, 1))
                assert not await pairing.put_characteristics(changes)
                await api.packet(f"{LEGACY}/renamed/remote/set", "ir_code_to_send")
                await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter")
                if target := os.environ.get("IR_THERMAL"):
                    aid = accessories[target]
                    chars = {
                        service_type(c): c
                        for service in reversed(items[aid])
                        for c in service["characteristics"]
                    }
                    chars["B0"] = next(
                        c
                        for svc in items[aid]
                        if service_type(svc) == "BC"
                        for c in svc["characteristics"]
                        if service_type(c) == "B0"
                    )
                    print("Thermal characteristics", list(chars))
                    assert chars["29"]["value"] < 50
                    async with session.get(BASE + "/api/states/" + target) as response:
                        device = (await response.json())["attributes"]["ir_studio_id"]
                    state = await api.state()
                    record = state["virtual"][device]
                    signals = (
                        await api.call("ir_studio_v2/export", group=record["group"])
                    )["commands"]
                    api.events.clear()
                    for characteristic, value, action, count in [
                        ("12", 23, "temperature_up", 1),
                        ("29", 50, "fan_up", 2),
                        ("B6", 1, "oscillate_toggle", 1),
                        ("BF", 1, "auto", 1),
                        *(
                            [("B2", 2, "cool", 1), ("B2", 0, "auto", 1)]
                            if record.get("homekit_modes")
                            else []
                        ),
                        ("B0", 0, "power_toggle", 1),
                    ]:
                        char = chars[characteristic]
                        print(characteristic, char.get("value"), value)
                        assert not await pairing.put_characteristics(
                            [(aid, char["iid"], value)]
                        )
                        for _ in range(count):
                            await api.packet(
                                f"{NATIVE}/shared-name/set",
                                "ir_emitter",
                                signals[record["actions"][action]]["signal"],
                            )
                    await asyncio.sleep(0.5)
                    await api.state()
                    assert not any(
                        e["event"].get("topic") == NATIVE + "/shared-name/set"
                        for e in api.events
                    )
                    print(
                        "PASS thermal HomeKit temperature, speed, swing, auto and power"
                    )
                if switch := os.environ.get("IR_SWITCH"):
                    aid = accessories[switch]
                    power = next(
                        c
                        for svc in items[aid]
                        for c in svc["characteristics"]
                        if service_type(c) == "25"
                    )
                    assert power["value"]
                    addr = (aid, power["iid"])
                    for on in (False, True):
                        assert not await pairing.put_characteristics([(*addr, on)])
                        await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter")
                        await asyncio.sleep(1)
                        async with session.get(
                            BASE + "/api/states/" + switch
                        ) as response:
                            assert (await response.json())["state"] == (
                                "on" if on else "off"
                            )
                        assert (await pairing.get_characteristics([addr]))[addr][
                            "value"
                        ] == on
                    print("PASS HomeKit switch write, MQTT and readback")
                await pairing.close()
                print(
                    "PASS HomeKit pairing, native climate and curtain HAP writes reach MQTT"
                )


if __name__ == "__main__":
    asyncio.run(run())
