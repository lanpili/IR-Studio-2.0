"""Exercise full backup and route changes on the isolated HA instance only."""

import asyncio
import gzip
import json
import os
from uuid import uuid4

import aiohttp
from core_smoke import API, BASE, DOMAIN, NATIVE, entity

URL = f"{BASE}/api/{DOMAIN}/backup"
NATIVE_OUT = f"{NATIVE}/shared-name/set"
LEGACY_OUT = "test-first-z2m/renamed/remote/set"


async def authenticate(ws, token):
    await ws.receive_json()
    await ws.send_json({"type": "auth", "access_token": token})
    assert (await ws.receive_json())["type"] == "auth_ok"
    return API(ws)


async def backup(session):
    async with session.get(URL) as response:
        assert response.status == 200, await response.text()
        return json.loads(gzip.decompress(await response.read()))


async def restore(session, document, action="preview", token=None):
    raw = json.dumps(document, separators=(",", ":")).encode()
    headers = {"X-IR-Studio-Preview": token} if token else {}
    async with session.post(
        f"{URL}?action={action}", data=gzip.compress(raw, mtime=0), headers=headers
    ) as response:
        return response.status, await response.json()


async def run():
    token = os.environ["IR_TEST_TOKEN"]
    async with aiohttp.ClientSession(
        headers={"Authorization": f"Bearer {token}"}
    ) as session:
        async with session.get(BASE + "/api/config") as response:
            assert (await response.json())["location_name"] == "IR Studio 2.0 test"
        async with (
            session.ws_connect(BASE + "/api/websocket") as ws,
            session.ws_connect(BASE + "/api/websocket") as action_ws,
        ):
            api, runner = (
                await authenticate(ws, token),
                await authenticate(action_ws, token),
            )
            baseline = await backup(session)
            original = baseline["data"]
            assert original["virtual"] and original["commands"] and original["catalogs"]
            vuid = uuid4().hex
            command = next(iter(original["commands"]))
            original["virtual"][vuid] = {
                "kind": "switch",
                "name": "Restored switch",
                "device": uuid4().hex,
                "actions": {"on": command, "off": command},
            }
            # Use a full backup whose uncompressed JSON exceeds the old WS upload limit.
            signal = {
                "timings": [560, -560] * 2048,
                "modulation": 38000,
                "repeat_count": 0,
            }
            catalog = {
                "name": "Restore fixture",
                "min": 5,
                "max": 40,
                "step": 1,
                "modes": ["cool"],
                "fans": ["auto"],
                "off": signal,
                "commands": {"cool": {"auto": {str(t): signal for t in range(5, 41)}}},
            }
            for _ in range(6):
                original["catalogs"][uuid4().hex] = catalog
            assert len(json.dumps(baseline, separators=(",", ":"))) > 3_500_000
            status, preview = await restore(session, baseline)
            assert status == 200, preview
            assert (
                preview["added"]["virtual"] == 1 and preview["added"]["catalogs"] == 6
            )
            assert preview["missing_emitters"] == [
                {
                    "id": vuid,
                    "name": "Restored switch",
                    "emitter": original["virtual"][vuid]["device"],
                }
            ]
            assert vuid not in (await api.state())["virtual"]
            await api.mutate("edit_group", name=f"Preview changed {vuid}")
            status, stale = await restore(
                session, baseline, "restore", preview["token"]
            )
            assert (status, stale["error"]) == (400, "backup_preview_changed")
            assert vuid not in (await api.state())["virtual"]

            status, preview = await restore(session, baseline)
            assert status == 200 and not preview["conflicts"], preview
            status, report = await restore(
                session, baseline, "restore", preview["token"]
            )
            assert status == 200, report
            entries = await api.wait(
                api.entities,
                lambda items: any(item.get("unique_id") == vuid for item in items),
            )
            assert entity(entries, vuid)["entity_id"] == "switch.restored_switch"
            restored = await backup(session)
            before_conflict = await backup(session)
            restored["data"]["commands"][command]["name"] = "Conflicting edit"
            status, preview = await restore(session, restored)
            assert status == 200 and preview["conflict_count"] == 1, preview
            status, conflict = await restore(
                session, restored, "restore", preview["token"]
            )
            assert (status, conflict["error"]) == (400, "backup_conflict")
            assert await backup(session) == before_conflict
            print(
                "PASS full backup >3.5 MB, preview, offline binding, stale guard and atomic conflict rejection"
            )

            state = await api.state()
            devices = {item["network"]: item for item in state["devices"]}
            primary, alternate = devices[NATIVE]["id"], devices["test-first-z2m"]["id"]
            await api.call("mqtt/subscribe", topic="test/#")
            await api.call("mqtt/subscribe", topic="test-first-z2m/#")
            await asyncio.sleep(1.5)
            command = next(
                item["id"]
                for item in state["commands"]
                if item["name"] == "Open & <test>"
            )
            send = await api.mutate("send", device=primary, command=command)
            assert (send["status"], send["name"], send["network"], send["topic"]) == (
                "mqtt_published",
                "shared-name",
                NATIVE,
                NATIVE_OUT,
            )
            await api.packet(NATIVE_OUT, "ir_emitter")
            assert (
                next(
                    item
                    for item in (await api.state())["devices"]
                    if item["id"] == primary
                )["last_send"]["topic"]
                == NATIVE_OUT
            )
            record = {
                "kind": "remote",
                "name": "Route cancel fixture",
                "device": primary,
                "actions": {"fire": command},
            }
            key = await api.mutate("create_virtual", **record)
            entries = await api.wait(
                api.entities,
                lambda items: any(item.get("unique_id") == key for item in items),
            )
            target = entity(entries, key)["entity_id"]
            api.events.clear()
            task = asyncio.create_task(
                runner.call(
                    "call_service",
                    failure="emitter_changed",
                    domain="remote",
                    service="send_command",
                    service_data={
                        "entity_id": target,
                        "command": ["fire", "fire"],
                        "delay_secs": 3,
                    },
                )
            )
            await api.packet(NATIVE_OUT, "ir_emitter")
            await api.mutate(
                "create_virtual", **{**record, "device": alternate}, id=key
            )
            await asyncio.wait_for(task, timeout=2)
            await asyncio.sleep(3.2)
            await api.state()
            assert not any(
                item.get("event", {}).get("topic") in {NATIVE_OUT, LEGACY_OUT}
                for item in api.events
            )
            assert entity(await api.entities(), key)["entity_id"] == target
            await runner.service(
                "remote", "send_command", entity_id=target, command=["fire"]
            )
            await api.packet(LEGACY_OUT, "ir_code_to_send")
            print(
                "PASS MQTT diagnostics, cancel pending sequence on rebind, same entity ID and no broadcast"
            )


if __name__ == "__main__":
    asyncio.run(run())
