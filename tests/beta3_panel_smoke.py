"""Test the Beta.3 panel on the isolated HA fixture in Chromium."""

import asyncio
import json
import os
from time import time
from uuid import uuid4

from core_smoke import BASE, LEGACY, NATIVE
from playwright.async_api import async_playwright, expect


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
        nav = panel.locator("nav")
        await nav.get_by_role("button", name="Shared commands").click()
        await panel.get_by_role("button", name="New group").click()
        dialog = panel.locator("dialog")
        group_name = f"Panel group {uuid4().hex[:6]}"
        await dialog.get_by_label("Name", exact=True).fill(group_name)
        await dialog.get_by_role("button", name="Save changes").click()
        accordion = panel.locator("details.group").filter(has_text=group_name)
        await expect(accordion).to_be_visible()
        await accordion.get_by_role("button", name="+ Learn new command").click()
        await expect(dialog.get_by_label("Learning device")).to_be_visible()
        await expect(dialog.get_by_label("Test emitter")).to_be_visible()
        await dialog.get_by_role("button", name="Cancel", exact=True).click()
        await accordion.locator("summary").click()
        await expect(
            accordion.get_by_role("button", name="+ Learn new command")
        ).not_to_be_visible()

        await nav.get_by_role("button", name="Virtual devices").click()
        await panel.get_by_role("button", name="Create device").click()
        switch_name = f"Panel switch {uuid4().hex[:6]}"
        await dialog.get_by_label("Name", exact=True).fill(switch_name)
        await dialog.get_by_label("Device type").select_option("switch")
        emitter = dialog.locator('select[name="device"]')
        await expect(emitter).to_have_value("")
        await emitter.select_option(label=f"shared-name · {NATIVE}")
        await dialog.get_by_role("button", name="Next").click()
        await (
            dialog.locator(".mapping")
            .nth(0)
            .locator("select[data-mapping-command]")
            .select_option(label="Living room.Open & <test>")
        )
        await (
            dialog.locator(".mapping")
            .nth(1)
            .locator("select[data-mapping-command]")
            .select_option(label="Living room.Close curtain")
        )
        await dialog.get_by_role("button", name="Create device").click()
        row = panel.locator("#virtual .row").filter(has_text=switch_name)
        await expect(row).to_contain_text(NATIVE)
        await row.get_by_role("button", name="Edit").click()
        await dialog.locator('select[name="device"]').select_option(
            label=f"renamed/remote · {LEGACY}"
        )
        await dialog.get_by_role("button", name="Next").click()
        await dialog.get_by_role("button", name="Save changes").click()
        await expect(row).to_contain_text(LEGACY)
        await nav.get_by_role("button", name="IR catalogs").click()
        await expect(panel.locator("#catalog-results")).to_contain_text("smartir")
        await panel.get_by_role("button", name="Match an AC remote").click()
        await expect(dialog.get_by_label("Learning device")).to_be_visible()
        await dialog.get_by_role("button", name="Cancel", exact=True).click()
        for width in (390, 768, 1280):
            await page.set_viewport_size({"width": width, "height": 900})
            assert await panel.locator("main").evaluate(
                "(node) => node.scrollWidth <= node.clientWidth"
            )
        await panel.evaluate(
            "(element) => element.style.setProperty('--card-background-color', '#202124')"
        )
        await expect(panel.locator("#catalog-results")).to_have_css(
            "background-color", "rgb(32, 33, 36)"
        )
        assert not errors, errors
        await browser.close()
    print(
        "PASS grouped panel, learning and matching dialogs, explicit emitter selection and editing, mobile/tablet/desktop"
    )


if __name__ == "__main__":
    asyncio.run(run())
