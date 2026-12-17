"""Test the live Lovelace dashboard and IR Studio panel after import_smoke.py."""

import asyncio
import json
import os
from time import time
from uuid import uuid4

import aiohttp
from core_smoke import API, BASE, DOMAIN, NATIVE, entity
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
            key, record = next(
                (k, r)
                for k, r in state["virtual"].items()
                if "temperature_down" in r.get("actions", {})
            )
            actions = record["actions"]
            codes = (await api.call(DOMAIN + "/export"))["commands"]
            target = entity(await api.entities(), key)["entity_id"]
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
                    config={"views": [{"title": "Test", "cards": []}]},
                )
                await api.call("mqtt/subscribe", topic="test/#")
                await browser(api, record, target, path, codes, actions)
                await api.call(
                    "fire_event",
                    event_type="ir_studio_test_action",
                    event_data={"entity": target},
                )
                await api.packet(
                    NATIVE + "/shared-name/set",
                    "ir_emitter",
                    codes[actions["fan_down"]]["signal"],
                )
                print("PASS Home Assistant automation -> send_action -> MQTT")
            finally:
                await api.call(
                    "lovelace/dashboards/delete", dashboard_id=dashboard["id"]
                )


async def browser(api, record, target, path, codes, actions):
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
        await page.goto(BASE + "/ir_studio_v2", wait_until="domcontentloaded")
        panel = page.locator("ir-studio-v2-panel")
        await expect(panel.get_by_role("heading", name="IR Studio 2.0")).to_be_visible(
            timeout=30000
        )
        page.set_default_timeout(7000)
        await panel.locator("nav").get_by_text("Virtual devices", exact=True).click()
        await panel.get_by_role("button", name="Create device").click()
        form = panel.locator("#virtual-wizard")
        await form.locator("[name=name]").fill(path)
        await form.locator("[name=kind]").select_option("fan")
        await form.locator("[name=device]").select_option(record["device"])
        group = codes[actions["fan_up"]]["group"]
        await form.locator("[name=group]").select_option(group)
        await form.locator("#virtual-submit").click()
        await form.locator("[data-action=preview_remote]").click()
        await expect(form.locator("ir-studio-remote button")).to_have_count(10)
        await form.locator("#virtual-submit").click()
        await expect(form).not_to_be_visible()
        new = next(
            v for v in (await api.state())["virtual"].values() if v["name"] == path
        )
        assert not new.get("button_ids") and new["actions"] == {
            k: v for k, v in actions.items() if codes[v]["group"] == group
        }
        print("PASS HP10-only group wizard with 10 mappings and no buttons")
        row = panel.locator("#virtual .row").filter(has_text=record["name"])
        await row.locator("[data-action=open_remote]").click()
        await expect(panel.locator("#live-remote button")).to_have_count(len(actions))
        await panel.locator("[data-action=add_card]").click()
        select = panel.locator("#dialog select")
        await select.select_option(label=path + " · Test")
        await panel.locator("#dialog > button").click()
        await api.wait(
            lambda: api.call("lovelace/config", url_path=path),
            lambda c: len(c["views"][0]["cards"]) == 1,
        )
        await page.goto(BASE + "/" + path + "/0", wait_until="domcontentloaded")
        card = page.locator("ir-studio-remote")
        await expect(card.locator("button")).to_have_count(len(actions), timeout=20000)
        assert await card.evaluate("el=>el.config.entity") == target
        await card.evaluate(
            """el=>{const ed=el.constructor.getConfigElement();ed.hass=el.client;ed.setConfig(el.config);ed.addEventListener('config-changed',ev=>el.setConfig(ev.detail.config));document.body.append(ed)}"""
        )
        editor = page.locator("ir-studio-editor")
        await editor.locator("input").first.fill("Test label")
        await editor.locator("input").first.dispatch_event("change")
        await expect(card.locator("button").first).to_contain_text("Test label")
        await editor.locator("button").nth(1).evaluate("el=>el.click()")
        await expect(card.locator("button").nth(1)).to_contain_text("Test label")
        await editor.evaluate("el=>el.remove()")
        topic = NATIVE + "/shared-name/set"
        for key in [
            "power_toggle",
            "fan_up",
            "fan_down",
            "temperature_up",
            "temperature_down",
            "cool",
            "auto",
            "oscillate_toggle",
            "night_toggle",
            "info",
        ]:
            await card.locator(f'[data-key="{key}"]').click()
            await api.packet(topic, "ir_emitter", codes[actions[key]]["signal"])
        print("PASS panel, dashboard, visual editor, 10 HP10 commands")
        api.events.clear()
        up = card.locator('[data-key="fan_up"]')
        await up.hover()
        await page.mouse.down()
        await asyncio.sleep(1.65)
        await page.mouse.up()
        await asyncio.sleep(0.3)
        await api.state()

        def count():
            return sum(e["event"].get("topic") == topic for e in api.events)

        sent = count()
        assert 2 <= sent <= 3, sent
        await asyncio.sleep(0.9)
        await api.state()
        assert count() == sent
        assert not errors, errors
        print("PASS hold rate and release")
        await browser.close()


asyncio.run(run())
