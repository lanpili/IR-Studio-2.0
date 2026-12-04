"""Verify full-backup and mapping preset controls in the actual HA panel."""

import asyncio
import gzip
import json
import os
from time import time
from uuid import uuid4

from core_smoke import BASE, NATIVE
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

        await (
            panel.locator("nav")
            .get_by_role("button", name="Settings", exact=True)
            .click()
        )
        async with page.expect_download() as event:
            await panel.get_by_role("button", name="Download full backup").click()
        saved = await event.value
        filename = await saved.path()
        assert (
            json.loads(gzip.decompress(filename.read_bytes()))["format"]
            == "ir_studio_v2.backup"
        )
        await panel.locator("#backup-file").set_input_files(filename)
        dialog = panel.locator("dialog")
        await expect(
            dialog.get_by_role("heading", name="Restore preview")
        ).to_be_visible()
        await dialog.get_by_role("button", name="Apply restore").click()
        await expect(panel.locator("#notice")).to_have_text("Backup restored.")

        await (
            panel.locator("nav")
            .get_by_role("button", name="Virtual devices", exact=True)
            .click()
        )
        await panel.get_by_role("button", name="Create device").click()
        await dialog.locator('input[name="name"]').fill("Preset fan " + uuid4().hex[:6])
        await dialog.locator('select[name="kind"]').select_option("fan")
        await dialog.locator('select[name="device"]').select_option(
            label=f"shared-name · {NATIVE}"
        )
        await dialog.get_by_role("button", name="Next").click()
        await dialog.locator("#mapping-preset").select_option("speed")
        await dialog.locator("#mapping-preset-value").fill("75")
        await dialog.get_by_role("button", name="Add function").click()
        row = dialog.locator(".mapping").last
        await expect(row.locator("[data-mapping-name]")).to_have_value("speed:75")
        await row.locator("[data-mapping-command]").select_option(
            label="Living room.Close curtain"
        )
        await row.get_by_role("button", name="Test send").click()
        await expect(dialog.locator(".dialog-notice")).to_contain_text(
            "Published to MQTT"
        )
        await expect(dialog.locator(".dialog-notice")).to_contain_text(
            f"{NATIVE}/shared-name/set"
        )
        assert not errors, errors
        await browser.close()
    print(
        "PASS browser backup download/preview/restore and guided mapping preset with test diagnostics"
    )


if __name__ == "__main__":
    asyncio.run(run())
