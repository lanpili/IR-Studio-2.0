"""Run after core_smoke against the disposable HA, passing the pinned HP10 file."""

import asyncio
import base64
import hashlib
import json
import os
import sys
from pathlib import Path
from time import time
from uuid import uuid4

import aiohttp
from core_smoke import API, BASE, DOMAIN, NATIVE, entity
from playwright.async_api import async_playwright, expect

MAPPING = dict(
    zip(
        [
            "Power",
            "Info",
            "Fan+",
            "Fan-",
            "Heat+",
            "Heat-",
            "Auto",
            "Cool",
            "Oscillate",
            "Night",
        ],
        [
            "power_toggle",
            "info",
            "fan_up",
            "fan_down",
            "temperature_up",
            "temperature_down",
            "auto",
            "cool",
            "oscillate_toggle",
            "night_toggle",
        ],
        strict=True,
    )
)


async def browser_test(sample, emitter, name):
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
        await panel.locator("nav").get_by_text("Shared commands", exact=True).click()
        fixtures = {
            "raw.yaml": b"remote_transmitter.transmit_raw:\n  carrier_frequency: 38kHz\n  code: [9000, -4500, 560]",
            "test.json": b'{"brand":"Test","model":"ABC","commands":{"Aux":[560,560,560]}}',
            "pronto.hex": b"0000 006D 0002 0000 0156 00AB 0015 0015",
            "bl.txt": base64.b64encode(bytes.fromhex("26000600101010000d05")),
        }
        await panel.locator("#file").set_input_files(
            [
                dict(name=k, mimeType="text/plain", buffer=v)
                for k, v in {sample.name: sample.read_bytes(), **fixtures}.items()
            ]
        )
        form = panel.locator("#import-preview")
        await expect(form).to_be_visible()
        assert await form.locator("[data-code]").count() == 14, await form.inner_text()
        await form.locator("[name=destination]").select_option("new")
        assert await form.locator("[name=kind]").input_value() == "fan"
        await form.locator("[data-name]").nth(10).fill("Pulse")
        await form.locator("[data-action-name]").nth(10).fill("button:Manual")
        await form.locator("[name=device]").select_option(emitter)
        await form.locator("[name=deviceName]").fill(name)
        for i, field in enumerate(await form.locator("[data-group-name]").all()):
            await field.fill(name + str(i))
        await form.locator("[data-action=preview_remote]").click()
        await expect(form.locator("ir-studio-remote button")).to_have_count(14)
        await form.locator("[type=submit]").click()
        await expect(form).not_to_be_visible()
        assert not errors, errors
        await browser.close()


async def run():
    sample = Path(sys.argv[1])
    assert (
        hashlib.sha256(sample.read_bytes()).hexdigest()
        == "636e379fc049265cb31d77912141c6028fbbd19e5166be4038b496d2e234eb75"
    )
    token = os.environ["IR_TEST_TOKEN"]
    async with aiohttp.ClientSession() as session:
        async with session.get(
            BASE + "/api/config", headers={"Authorization": "Bearer " + token}
        ) as r:
            assert (await r.json())["location_name"] == "IR Studio 2.0 test"
        async with session.ws_connect(
            BASE + "/api/websocket", max_msg_size=32000000
        ) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            api = API(ws)
            emitter = next(
                d["id"]
                for d in (await api.state())["devices"]
                if d["network"] == NATIVE
            )
            name = "HP" + uuid4().hex[:6]
            await browser_test(sample, emitter, name)
            state = await api.state()
            record = next(v for v in state["virtual"].values() if v["name"] == name)
            assert len(record["actions"]) == 14
            saved = (await api.call(DOMAIN + "/export"))["commands"]
            manual = saved[record["actions"]["button:Manual"]]
            assert manual["name"] == "Pulse" and manual["signal"]["timings"] == [
                9000,
                -4500,
                560,
            ]
            await api.call("mqtt/subscribe", topic="test/#")
            await asyncio.sleep(1.5)
            for line in sample.read_text().splitlines():
                if line.startswith("name: "):
                    key = line[6:]
                if line.startswith("data: "):
                    uid = record["actions"][MAPPING[key]]
                    sig = dict(
                        timings=[
                            int(x) * (-1) ** i for i, x in enumerate(line[6:].split())
                        ],
                        modulation=38000,
                        repeat_count=0,
                    )
                    assert saved[uid]["signal"] == sig
                    await api.mutate("send", device=emitter, command=uid)
                    await api.packet(f"{NATIVE}/shared-name/set", "ir_emitter", sig)
            entries = await api.entities()
            fan_id = next(k for k, v in state["virtual"].items() if v["name"] == name)
            await api.service(
                "fan", "toggle", entity_id=entity(entries, fan_id)["entity_id"]
            )
            await api.packet(
                f"{NATIVE}/shared-name/set",
                "ir_emitter",
                saved[record["actions"]["power_toggle"]]["signal"],
            )
            assert not record.get("button_ids")
            primary = entity(entries, fan_id)
            assert (
                len([e for e in entries if e.get("device_id") == primary["device_id"]])
                == 1
            )
            await api.service(
                DOMAIN, "send_action", entity_id=primary["entity_id"], action="fan_up"
            )
            await api.packet(
                f"{NATIVE}/shared-name/set",
                "ir_emitter",
                saved[record["actions"]["fan_up"]]["signal"],
            )
            selection = [MAPPING[k] for k in ["Fan+", "Fan-", "Heat+", "Heat-", "Cool"]]
            await api.mutate("create_virtual", **record, id=fan_id, buttons=selection)
            edited = (await api.state())["virtual"][fan_id]
            assert set(edited["button_ids"]) == set(selection)
            entries = await api.entities()
            for step in ("Fan+", "Fan-", "Heat+", "Heat-", "Cool"):
                action = MAPPING[step]
                await api.service(
                    "button",
                    "press",
                    entity_id=entity(entries, edited["button_ids"][action])[
                        "entity_id"
                    ],
                )
                await api.packet(
                    f"{NATIVE}/shared-name/set",
                    "ir_emitter",
                    saved[record["actions"][action]]["signal"],
                )
            await api.mutate(
                "create_virtual",
                **record,
                id=fan_id,
                buttons=[],
                failure="confirm_remove",
            )
            await api.mutate(
                "create_virtual", **record, id=fan_id, buttons=[], confirm_remove=True
            )
            assert (
                primary["entity_id"]
                == entity(await api.entities(), fan_id)["entity_id"]
            )
            assert not (await api.state())["virtual"][fan_id].get("button_ids")
            print("PASS toggle, relative speed, heat steps and cooling")
            print(
                "PASS five formats, new device, 10 HP10 signals persisted and delivered over MQTT"
            )
            p = await api.mutate(
                "preview_file", source=sample.read_text(), filename=sample.name
            )
            row = dict(
                group=name + "0",
                name="Power",
                signal=p["rows"][0]["signal"],
                action="button:Dyson",
                overwrite=False,
            )
            await api.mutate(
                "commit_import",
                rows=[row],
                revision=p["revision"],
                failure=name + "0.Power: command_exists",
            )
            row["overwrite"] = True
            climate = next(
                k for k, v in state["virtual"].items() if v["kind"] == "climate"
            )
            await api.mutate(
                "commit_import", rows=[row], existing=climate, revision=p["revision"]
            )
            assert (await api.state())["virtual"][climate]["actions"][
                "button:Dyson"
            ] == record["actions"]["power_toggle"]
            await api.mutate(
                "commit_import",
                rows=[row],
                revision=p["revision"],
                failure="backup_preview_changed",
            )
            print(
                "PASS conflict, stable ID overwrite, climate extension and stale preview"
            )
            mixed = await api.mutate(
                "preview_file",
                filename="mixed.json",
                source='{"commands":{"Good":[550,550,550],"Bad":"0000 006D"}}',
            )
            assert mixed["rows"][1]["error"] == "invalid_pronto"
            await api.mutate(
                "commit_import",
                rows=[
                    dict(
                        group=name,
                        name="Good",
                        signal=mixed["rows"][0]["signal"],
                        action="",
                        overwrite=False,
                    )
                ],
                revision=mixed["revision"],
            )
            standalone = next(
                x
                for x in (await api.state())["commands"]
                if x["group"] == name and x["name"] == "Good"
            )
            await api.mutate("delete", command=standalone["id"])
            assert all(
                x["id"] != standalone["id"] for x in (await api.state())["commands"]
            )
            print("PASS per-row errors, library-only import and deletion")


asyncio.run(run())
