"""Test relative climate modes and sensor updates after import_smoke.py."""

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

            async def sensor(value):
                async with session.post(
                    BASE + "/api/states/sensor.ir_fixture",
                    json={
                        "state": value,
                        "attributes": {
                            "unit_of_measurement": "°F",
                            "device_class": "temperature",
                        },
                    },
                ) as resp:
                    assert resp.status in (200, 201)

            await sensor("68")
            name = "Climate HP10 " + uuid4().hex[:6]
            await api.call("mqtt/subscribe", topic="test/#")
            await browser(record, codes, name)
            state = await api.state()
            key, thermal = next(
                (k, r) for k, r in state["virtual"].items() if r["name"] == name
            )
            assert (
                thermal["kind"] == "thermal"
                and len(thermal["actions"]) == 10
                and "catalog" not in thermal
                and not thermal.get("button_ids")
            )
            entries = await api.entities()
            item = entity(entries, key)
            assert sum(e.get("device_id") == item["device_id"] for e in entries) == 1
            target = item["entity_id"]
            assert target.startswith("climate.")

            async def current():
                async with session.get(BASE + "/api/states/" + target) as r:
                    return await r.json()

            topic = NATIVE + "/shared-name/set"

            async def packet(key):
                await api.packet(topic, "ir_emitter", codes[actions[key]]["signal"])

            async def control(service, **data):
                await api.service("climate", service, entity_id=target, **data)

            first = await current()
            assert first["attributes"]["fan_mode"] == "low"
            assert first["attributes"]["temperature"] == 22
            assert first["attributes"]["current_temperature"] == 20
            assert not any(e["event"].get("topic") == topic for e in api.events)
            await sensor("77")
            await api.wait(
                current, lambda s: s["attributes"]["current_temperature"] == 25
            )
            await sensor("unavailable")
            await api.wait(
                current, lambda s: s["attributes"].get("current_temperature") is None
            )
            await sensor("68")
            print("PASS single climate, silent calibration and live Fahrenheit sensor")
            await control("set_temperature", temperature=25)
            for _ in range(3):
                await packet("temperature_up")
            await control("set_fan_mode", fan_mode="5")
            for _ in range(2):
                await packet("fan_up")
            await control("set_swing_mode", swing_mode="on")
            await packet("oscillate_toggle")
            await control("set_swing_mode", swing_mode="on")
            await control("set_preset_mode", preset_mode="sleep")
            await packet("night_toggle")
            await api.service(
                DOMAIN, "send_action", entity_id=target, action="fan_down"
            )
            await packet("fan_down")
            a = (await current())["attributes"]
            assert (
                a["estimated_fan_level"],
                a["temperature"],
                a["swing_mode"],
                a["preset_mode"],
            ) == (4, 25, "on", "sleep")
            await control("set_fan_mode", fan_mode="auto")
            await packet("auto")
            assert (await current())["attributes"]["estimated_fan_level"] is None
            for mode, key_action in [("+", "fan_up"), ("−", "fan_down")]:
                await control("set_fan_mode", fan_mode=mode)
                await packet(key_action)
            assert (await current())["attributes"]["estimated_fan_level"] is None
            await control("set_hvac_mode", hvac_mode="fan_only")
            await packet("cool")
            await control("turn_off")
            await packet("power_toggle")
            await control("turn_off")
            await api.state()
            assert not any(e["event"].get("topic") == topic for e in api.events)
            assert "fan_only" in first["attributes"]["hvac_modes"]
            await browser(record, codes, name, edit=True)
            assert entity(await api.entities(), key)["entity_id"] == target
            assert (await current())["attributes"]["hvac_modes"] == [
                "off",
                "cool",
                "heat",
                "auto",
            ]
            await control("set_hvac_mode", hvac_mode="cool")
            await packet("cool")
            await control("set_hvac_mode", hvac_mode="auto")
            await packet("auto")
            await control("set_hvac_mode", hvac_mode="auto")
            assert (await current())["state"] == "auto"
            assert not any(e["event"].get("topic") == topic for e in api.events)
            print("PASS opt-in on existing device, stable ID and idempotent auto")
            await api.mutate(
                "calibrate",
                id=key,
                mode="heat",
                temperature=22,
                speed="3",
                swing="off",
                night="none",
            )
            print("PASS target, fan, swing, night, card sync, auto, cool and power")
            print(target)


async def browser(record, codes, name, edit=False):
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
        form = panel.locator("#virtual-wizard")
        if edit:
            await (
                panel.locator("#virtual .row")
                .filter(has_text=name)
                .locator('[data-action="virtual"]')
                .click()
            )
            option = form.locator("[name=homekit_modes]")
            assert not await option.is_checked()
            await option.check()
        else:
            await panel.get_by_role("button", name="Create device").click()
            form = panel.locator("#virtual-wizard")
            await form.locator("[name=name]").fill(name)
            await form.locator("[name=kind]").select_option("thermal")
            await form.locator("[name=device]").select_option(record["device"])
            await form.locator("[name=group]").select_option(
                codes[record["actions"]["fan_up"]]["group"]
            )
            await form.locator("[name=sensor]").select_option("sensor.ir_fixture")
        await form.locator("#virtual-submit").click()
        await form.locator("#virtual-submit").click()
        await expect(form).not_to_be_visible()
        await (
            panel.locator("#virtual .row")
            .filter(has_text=name)
            .locator("[data-action=calibrate]")
            .click()
        )
        cal = panel.locator("#calibration")
        await cal.locator("[name=mode]").select_option("heat")
        await cal.locator("[name=temperature]").fill("22")
        for k, v in dict(speed="3", swing="off", night="none").items():
            await cal.locator(f"[name={k}]").select_option(v)
        await cal.locator("[type=submit]").click()
        await expect(cal).not_to_be_visible()
        assert not errors, errors
        await browser.close()


asyncio.run(run())
