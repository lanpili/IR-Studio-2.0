"""Exercise IR Studio against an isolated, already configured HA Core instance."""

import asyncio
import json
import os
from pathlib import Path

import aiohttp

BASE = os.environ.get("IR_TEST_HA", "http://127.0.0.1:18123")
DOMAIN = "ir_studio_v2"
NATIVE = "test/second-z2m"
LEGACY = "test-first-z2m"
TIMINGS = [9000, -4500, 560, -560, 560]
SIGNAL = {"timings": TIMINGS, "modulation": 38000, "repeat_count": 0}
LEGACY_CODE = "CSgjlBEwAjACMAI="


class API:
    def __init__(self, ws):
        self.ws = ws
        self.number = 0
        self.events = []

    async def call(self, kind, *, failure=None, **fields):
        self.number += 1
        await self.ws.send_json({"id": self.number, "type": kind, **fields})
        while True:
            response = await self.ws.receive_json(timeout=10)
            if response["type"] == "event":
                self.events.append(response)
            elif response["id"] == self.number:
                if failure:
                    assert (
                        not response["success"]
                        and failure in response["error"].values()
                    ), response
                    return None
                assert response["success"], response
                return response.get("result")

    async def mutate(self, operation, *, failure=None, **data):
        return await self.call(
            DOMAIN + "/mutate", action=operation, data=data, failure=failure
        )

    async def state(self):
        return await self.call(DOMAIN + "/state")

    async def publish(self, topic, value, retain=False):
        await self.service(
            "mqtt", "publish", topic=topic, payload=json.dumps(value), retain=retain
        )

    async def service(self, domain, service, **service_data):
        return await self.call(
            "call_service", domain=domain, service=service, service_data=service_data
        )

    async def wait(self, function, predicate):
        for _ in range(50):
            data = await function()
            if predicate(data):
                return data
            await asyncio.sleep(0.12)
        raise AssertionError(f"State did not converge: {data}")

    async def packet(self, topic, key, expected=None):
        def find():
            for index, message in enumerate(self.events):
                event = message.get("event", {})
                if event.get("topic") != topic:
                    continue
                payload = json.loads(event["payload"])
                if key in payload and (expected is None or payload[key] == expected):
                    assert not event["retain"], event
                    self.events.pop(index)
                    return payload[key]
            return None

        for _attempt in range(60):
            await self.state()
            if (value := find()) is not None:
                return value
            await asyncio.sleep(0.1)
        raise AssertionError(f"Did not receive {key} on {topic}")

    async def entities(self):
        return await self.call("config/entity_registry/list")

    async def devices(self):
        return await self.call("config/device_registry/list")


def inventory(name, native=False):
    exposes = [
        {"property": key, "access": access}
        for key, access in (
            ("learn_ir_code", 2),
            ("learned_ir_code", 1),
            ("ir_code_to_send", 2),
        )
    ]
    if native:
        exposes += [
            {"property": "learned_ir_timings", "access": 1},
            {"property": "ir_emitter", "access": 2},
        ]
    return [
        {
            "ieee_address": "0x00124b0000000001",
            "friendly_name": name,
            "supported": True,
            "definition": {
                "model": "TS1201" if native else "ZS06",
                "vendor": "Test",
                "exposes": exposes,
            },
        },
        {
            "ieee_address": "0x00124b0000000002",
            "friendly_name": "light",
            "supported": True,
            "definition": {
                "exposes": [
                    {"name": "ir_code_to_send", "property": "brightness", "access": 2}
                ]
            },
        },
    ]


def device_id(devices, key):
    return next(item["id"] for item in devices if [DOMAIN, key] in item["identifiers"])


def entity(entities, uid):
    return next(
        item
        for item in entities
        if item.get("unique_id") == uid and item.get("platform") == DOMAIN
    )


async def run():
    token = os.environ["IR_TEST_TOKEN"]
    async with aiohttp.ClientSession(
        headers={"Authorization": f"Bearer {token}"}
    ) as session:
        async with session.get(BASE + "/api/config") as response:
            config = await response.json()
            assert config["version"] == "2026.12.0"
            assert config["location_name"] == "IR Studio 2.0 test", (
                "Use the isolated smoke-test instance"
            )
        index = BASE + "/api/config/config_entries/entry"
        async with session.get(index, params={"domain": DOMAIN}) as response:
            entries = await response.json()
        for entry in entries:
            async with session.delete(index + "/" + entry["entry_id"]) as response:
                assert response.status == 200, await response.text()
        flow_endpoint = BASE + "/api/config/config_entries/flow"
        async with session.post(flow_endpoint, json={"handler": DOMAIN}) as response:
            flow = await response.json()
            assert flow["type"] == "form", flow
        async with session.post(
            flow_endpoint + "/" + flow["flow_id"], json={}
        ) as response:
            flow = await response.json()
            assert (
                flow["type"] == "create_entry" and flow["result"]["state"] == "loaded"
            ), flow
        async with session.ws_connect(BASE + "/api/websocket") as ws:
            assert (await ws.receive_json())["type"] == "auth_required"
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            api = API(ws)
            await api.call("mqtt/subscribe", topic="test/#")
            await api.call("mqtt/subscribe", topic="test-first-z2m/#")
            await api.call(DOMAIN + "/subscribe")
            await asyncio.sleep(1.5)  # HA batches broker subscription updates.
            await api.publish(
                f"{LEGACY}/bridge/state", {"state": "online"}, retain=True
            )
            await api.publish(
                f"{NATIVE}/bridge/state", {"state": "online"}, retain=True
            )
            await api.publish(
                f"{LEGACY}/bridge/devices", inventory("shared-name"), retain=True
            )
            await api.publish(
                f"{NATIVE}/bridge/devices",
                inventory("shared-name", native=True),
                retain=True,
            )
            state = await api.wait(api.state, lambda data: len(data["devices"]) >= 2)
            devices = {item["network"]: item for item in state["devices"]}
            legacy, native = devices[LEGACY]["id"], devices[NATIVE]["id"]
            assert legacy != native
            assert all(
                item["address"] == "0x00124b0000000001" for item in devices.values()
            )
            assert [
                item["id"] for item in state["catalogs"] if item["id"] == "smartir-1000"
            ]
            print(
                "PASS two networks, nested base topic, duplicate name/IEEE isolation, capability filtering"
            )

            old = entity(
                await api.wait(
                    api.entities,
                    lambda items: any(
                        x.get("unique_id") == legacy + "_emitter" for x in items
                    ),
                ),
                legacy + "_emitter",
            )
            previous_device = device_id(await api.devices(), legacy)
            await api.publish(
                f"{LEGACY}/bridge/devices", inventory("renamed/remote"), retain=True
            )
            await api.wait(
                api.state,
                lambda d: any(
                    x["id"] == legacy and x["name"] == "renamed/remote"
                    for x in d["devices"]
                ),
            )
            assert (
                entity(await api.entities(), legacy + "_emitter")["entity_id"]
                == old["entity_id"]
            )
            assert device_id(await api.devices(), legacy) == previous_device
            print("PASS device rename preserves registry identities")

            legacy_topic = f"{LEGACY}/renamed/remote"
            await api.publish(
                legacy_topic, {"learned_ir_code": LEGACY_CODE}, retain=True
            )
            # The broker can echo a live retained publication as non-retained.
            # Complete that publication before arming the receiver.
            await asyncio.sleep(0.2)
            await api.mutate("learn", device=legacy)
            await api.packet(legacy_topic + "/set", "learn_ir_code", "ON")
            await api.mutate("learn", device=legacy, failure="learning_active")
            await api.mutate(
                "save",
                device=legacy,
                name="stale",
                group="Test",
                failure="nothing_learned",
            )
            await api.publish(legacy_topic, {"learned_ir_code": "invalid"})
            await api.mutate(
                "save",
                device=legacy,
                name="invalid",
                group="Test",
                failure="nothing_learned",
            )
            await api.publish(legacy_topic, {"learned_ir_code": LEGACY_CODE})
            await api.wait(
                api.state,
                lambda d: any(x["id"] == legacy and x["learned"] for x in d["devices"]),
            )
            open_id = await api.mutate(
                "save", device=legacy, name="Open & <test>", group="Living room"
            )
            await api.service(DOMAIN, "send", device=legacy, command=open_id)
            assert (
                await api.packet(legacy_topic + "/set", "ir_code_to_send")
                == LEGACY_CODE
            )
            await api.mutate("send", device=native, command=open_id)
            await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter", SIGNAL)
            print(
                "PASS learn, invalid/retained input handling, saved send via legacy and native payloads"
            )

            # Native MQTT discovery runs independently of the custom integration.
            mqtt_discovery = "homeassistant/infrared/ir_v2_smoke/config"
            await api.publish(
                mqtt_discovery,
                {
                    "schema": "emitter",
                    "unique_id": "mqtt_ir_v2_smoke",
                    "name": "MQTT Infrared Smoke",
                    "command_topic": "test/native_mqtt_command",
                },
                retain=True,
            )
            await api.wait(
                api.entities,
                lambda items: any(
                    e.get("unique_id") == "mqtt_ir_v2_smoke"
                    and e.get("platform") == "mqtt"
                    for e in items
                ),
            )
            print("PASS MQTT Infrared discovery alongside IR Studio")

            await api.mutate("learn", device=native)
            await api.publish(
                f"{NATIVE}/shared-name",
                {"learned_ir_timings": SIGNAL, "learned_ir_code": "ignored"},
            )
            await api.wait(
                api.state,
                lambda d: any(x["id"] == native and x["learned"] for x in d["devices"]),
            )
            close_id = await api.mutate(
                "save", device=native, name="Close", group="Living room"
            )
            await api.mutate(
                "update", command=close_id, name="Close curtain", group="Living room"
            )
            sample = (
                Path(__file__).resolve().parents[1]
                / "custom_components/ir_studio_v2/catalog/1000.json"
            )
            catalog_import = await api.mutate(
                "import", source=sample.read_text(encoding="utf-8")
            )
            assert catalog_import == {"commands": 0, "catalogs": 1}
            backup = await api.call(DOMAIN + "/export")
            await api.mutate("import", source=json.dumps(backup))
            await api.mutate(
                "import", source='{"format":"ir_studio"}', failure="invalid_import"
            )
            conflict = json.loads(json.dumps(backup))
            conflict["commands"][close_id]["name"] = "Conflict"
            await api.mutate(
                "import", source=json.dumps(conflict), failure="import_conflict"
            )
            assert await api.call(DOMAIN + "/export") == backup
            print(
                "PASS shared library, native receive, export/import round trip, atomic rejection"
            )

            cover = await api.mutate(
                "create_virtual",
                name="Smoke curtain",
                device=legacy,
                kind="cover",
                **{"open": open_id, "close": close_id, "stop": close_id},
            )
            climate = await api.mutate(
                "create_virtual",
                name="Smoke AC",
                device=native,
                kind="climate",
                catalog="smartir-1000",
            )
            cover_entity = entity(
                await api.wait(
                    api.entities,
                    lambda es: any(e.get("unique_id") == climate for e in es),
                ),
                cover,
            )["entity_id"]
            climate_entity = entity(await api.entities(), climate)["entity_id"]
            await api.mutate("delete", command=close_id, failure="command_in_use")
            await api.service("cover", "open_cover", entity_id=cover_entity)
            await api.packet(legacy_topic + "/set", "ir_code_to_send")
            await api.service("cover", "close_cover", entity_id=cover_entity)
            await api.packet(legacy_topic + "/set", "ir_code_to_send")
            await api.service("cover", "stop_cover", entity_id=cover_entity)
            await api.packet(legacy_topic + "/set", "ir_code_to_send")
            await api.service(
                "climate",
                "set_temperature",
                entity_id=climate_entity,
                temperature=22.4,
                hvac_mode="cool",
            )
            assert (
                len(
                    (await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter"))[
                        "timings"
                    ]
                )
                > 30
            )
            states = await api.call("get_states")
            climate_state = next(
                item for item in states if item["entity_id"] == climate_entity
            )
            assert climate_state["attributes"]["temperature"] == 22
            await api.service(
                "climate", "set_fan_mode", entity_id=climate_entity, fan_mode="high"
            )
            await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter")
            await api.service("climate", "turn_off", entity_id=climate_entity)
            await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter")
            print(
                f"PASS virtual climate and curtain service calls ({climate_entity}, {cover_entity})"
            )

            await api.call("config/device_registry/remove", device_id=previous_device)
            await api.publish(
                f"{LEGACY}/bridge/devices", inventory("renamed/remote"), retain=True
            )
            await api.wait(
                api.state,
                lambda d: any(
                    x["id"] == legacy and x["excluded"] for x in d["devices"]
                ),
            )
            assert not any(
                [DOMAIN, legacy] in x["identifiers"] for x in await api.devices()
            )
            async with session.get(
                BASE + f"/api/config/config_entries/entry?domain={DOMAIN}"
            ) as response:
                entry = (await response.json())[0]["entry_id"]
            async with session.post(
                BASE + f"/api/config/config_entries/entry/{entry}/reload"
            ) as response:
                assert response.status == 200, await response.text()
            await api.wait(
                api.state,
                lambda d: any(
                    x["id"] == legacy and x["excluded"] for x in d["devices"]
                ),
            )
            assert await api.call(DOMAIN + "/export") == backup
            await api.mutate("readd", device=legacy)
            await api.wait(
                api.entities,
                lambda es: any(e.get("unique_id") == legacy + "_emitter" for e in es),
            )
            await api.mutate("send", device=legacy, command=open_id)
            await api.packet(legacy_topic + "/set", "ir_code_to_send")
            print(
                "PASS native removal, retained rediscovery exclusion, persisted reload and manual re-add"
            )

            await api.publish(
                f"{NATIVE}/bridge/state", {"state": "offline"}, retain=True
            )
            await api.wait(
                api.state,
                lambda d: any(
                    x["id"] == native and not x["available"] for x in d["devices"]
                ),
            )
            await api.mutate(
                "send", device=native, command=open_id, failure="device_unavailable"
            )
            await api.publish(
                f"{NATIVE}/bridge/state", {"state": "online"}, retain=True
            )
            await api.wait(
                api.state,
                lambda d: any(
                    x["id"] == native and x["available"] for x in d["devices"]
                ),
            )
            print("PASS bridge offline and recovery")

            await api.mutate("learn", device=legacy)
            await api.packet(legacy_topic + "/set", "learn_ir_code", "ON")
            await api.mutate("cancel_learning", device=legacy)
            await api.packet(legacy_topic + "/set", "learn_ir_code", "OFF")
            await api.mutate("learn", device=legacy)
            await api.publish(legacy_topic + "/learned_ir_code", LEGACY_CODE)
            await api.wait(
                api.state,
                lambda d: any(x["id"] == legacy and x["learned"] for x in d["devices"]),
            )
            await api.mutate("learn", device=legacy)
            await asyncio.sleep(15.25)
            await api.packet(legacy_topic + "/set", "learn_ir_code", "OFF")
            await api.wait(
                api.state,
                lambda d: any(
                    x["id"] == legacy and x["timed_out"] for x in d["devices"]
                ),
            )
            print("PASS cancel, attribute-format learning, and timeout")


if __name__ == "__main__":
    asyncio.run(run())
