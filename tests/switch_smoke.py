"""Run after beta3_smoke. Re-run with CHECK_RESTORE=1 after restarting test HA."""

import asyncio
import json
import os
from time import time
from uuid import uuid4

import aiohttp
from core_smoke import API, BASE, NATIVE, entity
from playwright.async_api import async_playwright, expect


async def run():
    token = os.environ["IR_TEST_TOKEN"]
    async with aiohttp.ClientSession(
        headers={"Authorization": "Bearer " + token}
    ) as session:
        async with session.get(BASE + "/api/config") as response:
            assert (await response.json())["location_name"] == "IR Studio 2.0 test"
        async with session.ws_connect(
            BASE + "/api/websocket", max_msg_size=32000000
        ) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            api = API(ws)
            state = await api.state()
            name = "Switch slider fixture"
            if any(v["name"] == name for v in state["virtual"].values()):
                key = next(
                    uid for uid, r in state["virtual"].items() if r["name"] == name
                )
            else:
                sample = next(
                    r for r in state["virtual"].values() if r["kind"] == "switch"
                )
                emitter = next(
                    d["id"] for d in state["devices"] if d["network"] == NATIVE
                )
                key = await api.mutate(
                    "create_virtual",
                    name=name,
                    device=emitter,
                    kind="switch",
                    actions=sample["actions"],
                    buttons=["on"],
                )
            entries = await api.wait(
                api.entities,
                lambda entries: any(e.get("unique_id") == key for e in entries),
            )
            target = entity(entries, key)["entity_id"]

            async def current():
                async with session.get(BASE + "/api/states/" + target) as r:
                    return (await r.json())["state"]

            if os.getenv("CHECK_RESTORE"):
                await api.wait(current, lambda v: v == "on")
                print("PASS after real HA restart", target)
                return
            record = (await api.state())["virtual"][key]
            button = entity(entries, record["button_ids"]["on"])["entity_id"]
            topic = NATIVE + "/shared-name/set"
            path = "test-ir-" + uuid4().hex[:6]
            dashboard = await api.call(
                "lovelace/dashboards/create",
                url_path=path,
                title=path,
                show_in_sidebar=False,
                require_admin=True,
                mode="storage",
            )
            try:
                await api.call(
                    "lovelace/config/save",
                    url_path=path,
                    config={
                        "views": [
                            {
                                "title": "Test",
                                "cards": [
                                    {"type": "entities", "entities": [target]},
                                    {
                                        "type": "custom:ir-studio-remote",
                                        "entity": target,
                                    },
                                ],
                            }
                        ]
                    },
                )
                await api.call("mqtt/subscribe", topic="test/#")
                await asyncio.sleep(1.6)
                await api.service("switch", "turn_off", entity_id=target)
                await api.packet(topic, "ir_emitter")
                await browser(api, target, path, current, topic)
                await api.service("button", "press", entity_id=button)
                await api.packet(topic, "ir_emitter")
                assert await current() == "on"
                await api.publish(NATIVE + "/bridge/state", {"state": "offline"})
                try:
                    await api.wait(current, lambda v: v == "unavailable")
                    await api.mutate(
                        "virtual_action",
                        id=key,
                        action="off",
                        failure="device_unavailable",
                    )
                finally:
                    await api.publish(NATIVE + "/bridge/state", {"state": "online"})
                await api.wait(current, lambda v: v == "on")
                print("PASS optional button, offline, failed send, recovery", target)
            finally:
                await api.call(
                    "lovelace/dashboards/delete", dashboard_id=dashboard["id"]
                )


async def browser(api, target, path, current, topic):
    token = json.loads(os.environ["IR_BROWSER_TOKENS"])
    token.update(
        hassUrl=BASE, clientId=BASE + "/", expires=1000 * (time() + token["expires_in"])
    )
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=os.environ.get("IR_TEST_CHROMIUM", "/usr/bin/chromium"),
            args=["--no-sandbox", "--no-proxy-server"],
        )
        page = await browser.new_page(viewport={"width": 1080, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(error.message))
        await page.add_init_script(
            "localStorage.setItem('hassTokens', " + json.dumps(json.dumps(token)) + ")"
        )
        await page.goto(BASE + "/" + path + "/0", wait_until="domcontentloaded")
        row = page.locator("hui-toggle-entity-row")
        await expect(row).to_be_visible(timeout=25000)
        toggle = row.locator("ha-switch")
        await expect(toggle).to_have_count(1)
        await toggle.click()
        await api.packet(topic, "ir_emitter")
        await asyncio.sleep(12)
        assert await current() == "on"
        await expect(toggle).to_have_js_property("checked", True)
        await page.locator('ir-studio-remote [data-key="off"]').click()
        await api.packet(topic, "ir_emitter")
        await api.wait(current, lambda v: v == "off")
        await expect(toggle).to_have_js_property("checked", False)
        assert not errors, errors
        await browser.close()
        print("PASS native toggle stays on for 12 s and remote card switches it off")


asyncio.run(run())
