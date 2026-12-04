"""Verify normal-account authorization and independent removal on the test HA."""

import asyncio
import os
import secrets

import aiohttp
from core_smoke import API, BASE, DOMAIN


async def connect(ws, token):
    assert (await ws.receive_json())["type"] == "auth_required"
    await ws.send_json({"type": "auth", "access_token": token})
    assert (await ws.receive_json())["type"] == "auth_ok"
    return API(ws)


async def run():
    token = os.environ["IR_TEST_TOKEN"]
    auth = {"Authorization": f"Bearer {token}"}
    async with aiohttp.ClientSession() as session:
        async with session.get(BASE + "/api/config", headers=auth) as response:
            config = await response.json()
            assert config["version"] == "2026.12.0"
            assert config["location_name"] == "IR Studio 2.0 test"

        async def post(path, **kwargs):
            async with session.post(BASE + path, **kwargs) as response:
                assert response.status == 200, (path, response.status)
                return await response.json()

        async with session.ws_connect(BASE + "/api/websocket") as ws:
            admin = await connect(ws, token)
            username = f"ir_v2_test_{secrets.token_hex(4)}"
            password = secrets.token_urlsafe(24)
            result = await admin.call(
                "config/auth/create", name=username, group_ids=["system-users"]
            )
            user = result["user"]["id"]
            try:
                await admin.call(
                    "config/auth_provider/homeassistant/create",
                    user_id=user,
                    username=username,
                    password=password,
                )
                flow = await post(
                    "/auth/login_flow",
                    json={
                        "client_id": BASE + "/",
                        "redirect_uri": BASE + "/",
                        "handler": ["homeassistant", None],
                        "type": "authorize",
                    },
                )
                login = await post(
                    "/auth/login_flow/" + flow["flow_id"],
                    json={
                        "client_id": BASE + "/",
                        "username": username,
                        "password": password,
                    },
                )
                tokens = await post(
                    "/auth/token",
                    data={
                        "grant_type": "authorization_code",
                        "client_id": BASE + "/",
                        "code": login["result"],
                    },
                )
                async with session.ws_connect(
                    BASE + "/api/websocket"
                ) as regular_socket:
                    regular = await connect(regular_socket, tokens["access_token"])
                    for path in ("state", "subscribe", "export"):
                        await regular.call(DOMAIN + "/" + path, failure="unauthorized")
                    await regular.call(
                        DOMAIN + "/mutate",
                        action="import",
                        data={"source": "{}"},
                        failure="unauthorized",
                    )
                    await regular.call(
                        "call_service",
                        domain=DOMAIN,
                        service="send",
                        service_data={"command": "0" * 32, "device": "0" * 32},
                        failure="Unauthorized",
                    )
                credentials = {"Authorization": f"Bearer {tokens['access_token']}"}
                async with session.get(
                    f"{BASE}/api/{DOMAIN}/backup", headers=credentials
                ) as response:
                    assert response.status in (401, 403), response.status
                async with session.post(
                    f"{BASE}/api/{DOMAIN}/backup?action=preview",
                    headers=credentials,
                    data=b"{}",
                ) as response:
                    assert response.status in (401, 403), response.status
                print(
                    "PASS non-admin blocked from library, send and full backup endpoints"
                )
            finally:
                await admin.call("config/auth/delete", user_id=user)

            endpoint = BASE + "/api/config/config_entries/entry"
            async with session.get(
                endpoint, headers=auth, params={"domain": DOMAIN}
            ) as response:
                entry = (await response.json())[0]["entry_id"]
            before = {
                entity["entity_id"]
                for entity in await admin.entities()
                if entity.get("platform") == "mqtt"
            }
            assert before, "MQTT Infrared smoke entity is expected"
            async with session.delete(f"{endpoint}/{entry}", headers=auth) as response:
                assert response.status == 200
            after = await admin.entities()
            assert all(entity.get("platform") != DOMAIN for entity in after)
            assert {
                entity["entity_id"]
                for entity in after
                if entity.get("platform") == "mqtt"
            } == before
            await admin.call(DOMAIN + "/state", failure="studio_unavailable")
            panels = await admin.call("get_panels")
            assert DOMAIN not in panels
            print(
                "PASS independent uninstall removes entities and panel, preserves native MQTT entities"
            )


if __name__ == "__main__":
    asyncio.run(run())
