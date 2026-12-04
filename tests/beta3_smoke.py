"""Exercise group and virtual-device workflows after core_smoke on the test HA."""

import asyncio
import json
import os
from uuid import uuid4

import aiohttp
from core_smoke import API, BASE, DOMAIN, LEGACY, NATIVE, SIGNAL, entity

NATIVE_OUT = f"{NATIVE}/shared-name/set"
LEGACY_OUT = f"{LEGACY}/renamed/remote/set"


async def run():
    token = os.environ["IR_TEST_TOKEN"]
    async with aiohttp.ClientSession() as session:
        async with session.get(
            BASE + "/api/config", headers={"Authorization": f"Bearer {token}"}
        ) as response:
            assert (await response.json())["location_name"] == "IR Studio 2.0 test"
        async with session.ws_connect(BASE + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            api = API(ws)
            await api.call("mqtt/subscribe", topic="test/#")
            await api.call("mqtt/subscribe", topic="test-first-z2m/#")
            await asyncio.sleep(1.5)
            devices = {
                device["network"]: device for device in (await api.state())["devices"]
            }
            learner = devices[NATIVE]["id"]
            alternate = devices[LEGACY]["id"]
            for value in ("Curtain_A", "Curtain_B"):
                assert await api.mutate("edit_group", name=value)
            await api.mutate("edit_group", name="curtain_a", failure="group_exists")
            groups = {
                group["name"]: group["id"] for group in (await api.state())["groups"]
            }
            group_a = groups["Curtain_A"]
            group_b = groups["Curtain_B"]

            async def learn(signal):
                capture = await api.mutate("learn", device=learner)
                await api.packet(NATIVE_OUT, "learn_ir_code", "ON")
                await api.publish(
                    f"{NATIVE}/shared-name", {"learned_ir_timings": signal}
                )
                await api.wait(
                    api.state,
                    lambda data: any(
                        item["capture"] == capture and item["learned"]
                        for item in data["devices"]
                    ),
                )
                return {"device": learner, "capture": capture}

            capture_a = await learn(SIGNAL)
            await api.mutate("test_learned", **capture_a, emitter=alternate)
            await api.packet(LEGACY_OUT, "ir_code_to_send")
            command_a = await api.mutate(
                "save", **capture_a, group=group_a, name="Close"
            )
            await api.mutate(
                "save",
                **capture_a,
                group=group_a,
                name="close",
                failure="command_exists",
            )
            second_signal = {**SIGNAL, "timings": [9100, -4550, 570, -1690, 575]}
            capture_b = await learn(second_signal)
            await api.mutate("capture", **capture_a, failure="nothing_learned")
            command_b = await api.mutate(
                "save", **capture_b, group=group_b, name="Close"
            )
            await api.mutate("send", device=learner, command=command_a)
            await api.packet(NATIVE_OUT, "ir_emitter", SIGNAL)
            await api.mutate("send", device=learner, command=command_b)
            await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
            assert command_a != command_b
            await api.mutate("edit_group", group=group_a, name="Curtain_Workroom")
            await api.mutate("relearn", **capture_b, command=command_a)
            await api.mutate("send", device=learner, command=command_a)
            await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
            copy = await api.mutate("copy_group", group=group_b, name="Curtain_Copy")
            copied = await api.call(DOMAIN + "/export", group=copy)
            assert command_b not in copied["commands"] and len(copied["commands"]) == 1
            await api.mutate("import", source=json.dumps(copied))
            third = await api.mutate(
                "copy_command", group=group_b, command=command_b, name="Stop"
            )
            await api.mutate("update", command=third, group=group_a, name="Moved")
            await api.mutate("delete_group", group=copy)
            print(
                "PASS stable group and command IDs, learn/test/save, collisions, relearn, copy/move and group export"
            )

            name = "Beta3 source switch"
            original = {
                "name": name,
                "kind": "switch",
                "device": learner,
                "group": group_a,
                "actions": {"on": command_a, "off": third},
            }
            await api.mutate(
                "create_virtual",
                failure="required key not provided at 'device'",
                **{key: value for key, value in original.items() if key != "device"},
            )
            key = await api.mutate("create_virtual", **original)
            entries = await api.wait(
                api.entities,
                lambda items: any(item.get("unique_id") == key for item in items),
            )
            entity_id = entity(entries, key)["entity_id"]
            api.events.clear()
            await api.service("switch", "turn_on", entity_id=entity_id)
            await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
            assert not any(
                item.get("event", {}).get("topic") == LEGACY_OUT for item in api.events
            )
            await api.mutate(
                "create_virtual",
                **{**original, "device": alternate, "name": "Beta3 renamed switch"},
                id=key,
            )
            assert entity(await api.entities(), key)["entity_id"] == entity_id
            api.events.clear()
            await api.service("switch", "turn_off", entity_id=entity_id)
            await api.packet(LEGACY_OUT, "ir_code_to_send")
            assert not any(
                item.get("event", {}).get("topic") == NATIVE_OUT for item in api.events
            )
            await api.mutate("delete_group", group=group_a, failure="command_in_use")
            await api.publish(
                f"{LEGACY}/bridge/state", {"state": "offline"}, retain=True
            )
            await api.wait(
                api.state,
                lambda data: any(
                    item["id"] == alternate and not item["available"]
                    for item in data["devices"]
                ),
            )
            await api.mutate(
                "virtual_action", id=key, action="on", failure="device_unavailable"
            )
            assert not any(
                item.get("event", {}).get("topic") == NATIVE_OUT for item in api.events
            )
            await api.publish(
                f"{LEGACY}/bridge/state", {"state": "online"}, retain=True
            )
            print(
                "PASS exactly one selected emitter, in-place reassignment, stable entity ID, no offline fallback"
            )

            cases = [
                (
                    "fan",
                    {"on": command_a, "off": command_b, "speed:50": third},
                    "set_percentage",
                    {"percentage": 50},
                ),
                (
                    "light",
                    {"on": command_a, "off": command_b, "brightness:25": third},
                    "turn_on",
                    {"brightness": 64},
                ),
                (
                    "media_player",
                    {
                        "on": command_a,
                        "off": command_b,
                        "volume_up": third,
                        "volume_down": command_b,
                    },
                    "volume_up",
                    {},
                ),
                (
                    "remote",
                    {},
                    "send_command",
                    {"command": ["close", "moved"], "delay_secs": 0.01},
                ),
                ("custom", {"play": third}, "send_command", {"command": ["play"]}),
                ("button", {"Press": third}, "press", {}),
            ]
            for kind, actions, service, extra in cases:
                record = {
                    "name": f"Beta3 {kind}",
                    "kind": kind,
                    "device": learner,
                    "group": group_a,
                    "actions": actions,
                }
                key = await api.mutate("create_virtual", **record)
                if kind == "button":
                    record = (await api.state())["virtual"][key]
                    unique = record["button_ids"]["Press"]
                else:
                    unique = key
                entries = await api.wait(
                    api.entities,
                    lambda items: any(
                        item.get("unique_id") == unique for item in items
                    ),
                )
                entity_id = entity(entries, unique)["entity_id"]
                api.events.clear()
                await api.service(
                    "remote" if kind == "custom" else kind,
                    service,
                    entity_id=entity_id,
                    **extra,
                )
                await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
                if kind == "remote":
                    await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
            print(
                "PASS native fan, light, media player, remote, custom remote and button"
            )

            catalog = uuid4().hex
            profile = {
                "name": "Swing fixture",
                "min": 20,
                "max": 22,
                "step": 1,
                "modes": ["cool"],
                "fans": ["auto"],
                "swings": ["off", "vertical"],
                "off": SIGNAL,
                "commands": {
                    "cool": {
                        "auto": {
                            "off": {"20": SIGNAL, "21": SIGNAL, "22": SIGNAL},
                            "vertical": {
                                "20": second_signal,
                                "21": second_signal,
                                "22": second_signal,
                            },
                        }
                    }
                },
            }
            await api.mutate(
                "import",
                source=json.dumps(
                    {
                        "format": DOMAIN,
                        "version": 2,
                        "groups": {},
                        "commands": {},
                        "catalogs": {catalog: profile},
                    }
                ),
            )
            climate = await api.mutate(
                "create_virtual",
                kind="climate",
                name="Beta3 Swing",
                device=learner,
                catalog=catalog,
            )
            entries = await api.wait(
                api.entities,
                lambda items: any(item.get("unique_id") == climate for item in items),
            )
            climate_id = entity(entries, climate)["entity_id"]
            api.events.clear()
            await api.service(
                "climate", "set_hvac_mode", entity_id=climate_id, hvac_mode="cool"
            )
            await api.packet(NATIVE_OUT, "ir_emitter", SIGNAL)
            await api.service(
                "climate", "set_swing_mode", entity_id=climate_id, swing_mode="vertical"
            )
            await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
            await api.mutate("send", device=learner, command="Curtain_Workroom.Close")
            await api.packet(NATIVE_OUT, "ir_emitter", second_signal)
            print(
                "PASS saved full-state swing through native HA climate and qualified command name"
            )

            models = await api.mutate("catalog_search", query="大金", kind="climate")
            assert models["total"] >= 20 and all(
                row["brand"] == "Daikin" for row in models["profiles"]
            )
            no_match = await api.mutate(
                "catalog_match", captures=[SIGNAL], climate=True
            )
            assert no_match == []
            flipper = (
                "Filetype: IR signals file\nVersion: 1\n#\nname: Open\ntype: raw\n"
                "frequency: 38000\nduty_cycle: 0.33\ndata: 9000 4500 560 560 560\n"
            )
            imported = await api.mutate("import", source=flipper, name="Manual Curtain")
            assert imported["commands"] == 1
            print("PASS catalog search, no forced match and local Flipper import")


if __name__ == "__main__":
    asyncio.run(run())
