"""Render the actual HA sidebar panel in headless Chromium after core_smoke."""

import asyncio
import json
import os
from time import time

from playwright.async_api import async_playwright, expect

BASE = os.environ.get("IR_TEST_HA", "http://127.0.0.1:18123")


async def run():
    token = json.loads(os.environ["IR_BROWSER_TOKENS"])
    token.update(
        hassUrl=BASE, clientId=BASE + "/", expires=1000 * (time() + token["expires_in"])
    )
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=os.environ.get("IR_TEST_CHROMIUM", "/usr/bin/chromium"),
            args=["--no-sandbox", "--no-proxy-server"],
        )
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        await page.add_init_script(
            "localStorage.setItem('hassTokens', " + json.dumps(json.dumps(token)) + ")"
        )
        errors = []
        page.on("pageerror", lambda error: errors.append(error.message))
        await page.goto(BASE + "/ir_studio_v2", wait_until="domcontentloaded")
        panel = page.locator("ir-studio-v2-panel")
        await expect(panel.get_by_role("heading", name="IR Studio 2.0")).to_be_visible(
            timeout=30000
        )
        await panel.get_by_role(
            "button", name="Shared commands", exact=True
        ).first.click()
        await expect(panel.get_by_text("Open & <test>", exact=True)).to_be_visible(
            timeout=10000
        )
        await panel.get_by_role("searchbox").fill("close")
        await expect(panel.get_by_text("Close curtain", exact=True)).to_be_visible()
        await expect(panel.get_by_text("Open & <test>", exact=True)).to_have_count(0)
        await panel.get_by_role("button", name="Send", exact=True).click()
        await expect(panel.locator("#notice")).to_contain_text("Published to MQTT")
        for language, heading in (
            ("zh-Hans", "共享指令"),
            ("zh-Hant", "共用指令"),
            ("ja", "共有コマンド"),
            ("en", "Shared commands"),
        ):
            await panel.evaluate(
                "(panel, language) => { panel.hass = {...panel.client, locale: {...panel.client.locale, language}}; }",
                language,
            )
            await expect(panel.get_by_role("heading", name=heading)).to_be_visible()
        await page.set_viewport_size({"width": 390, "height": 844})
        assert await panel.locator("main").evaluate(
            "(node) => node.scrollWidth <= node.clientWidth"
        )
        assert not errors, errors
        print(
            "PASS actual HA panel, escaped command text, search, send, four locales and mobile width"
        )
        await browser.close()


if __name__ == "__main__":
    asyncio.run(run())
