"""Expose user-defined IR mappings as native HA buttons."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .virtual import VirtualDevice

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    studio = entry.runtime_data
    registry = er.async_get(hass)
    registered = {}

    @callback
    def sync(key, record):
        active = record.get("button_ids", {})
        existing = registered.setdefault(key, set())
        for uid in existing.difference(active.values()):
            entity_id = registry.async_get_entity_id("button", DOMAIN, uid)
            if entity_id is not None:
                registry.async_remove(entity_id)
        new = [
            StudioButton(studio, key, record, uid, action)
            for action, uid in active.items()
            if uid not in existing
        ]
        if new:
            async_add_entities(new)
        registered[key] = set(active.values())

    studio.platforms["buttons"] = sync
    for key, record in studio.library.data["virtual"].items():
        sync(key, record)


class StudioButton(VirtualDevice, ButtonEntity):
    """Keep each button ID stable while the parent device or mapping is edited."""

    def __init__(self, studio, key, record, uid, action):
        super().__init__(studio, key, record)
        self._attr_unique_id = uid
        self._attr_name = action.removeprefix("button:")

    async def async_press(self):
        async with self.lock:
            action = next(
                (
                    name
                    for name, key in self.record["button_ids"].items()
                    if key == self.unique_id
                ),
                None,
            )
            power = self.studio.power_entities.get(self.device_key)
            if power and action in ("on", "off"):
                await power.press_power(action, self._context)
            else:
                await self.send_action(action)
