"""Shared lifecycle for virtual climate and curtain entities."""

import asyncio

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .runtime import CHANGED


def setup_virtual(entry, kind, entity_type, async_add_entities):
    """Add the persisted entities and accept new devices from the panel."""
    studio = entry.runtime_data

    @callback
    def add(key, record):
        async_add_entities([entity_type(studio, key, record)])

    studio.platforms[kind] = add
    for key, record in studio.library.data["virtual"].items():
        if record["kind"] == kind:
            add(key, record)


class VirtualDevice(RestoreEntity):
    """Provide a separate registry device and track its blaster's availability."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_assumed_state = True

    def __init__(self, studio, key, record):
        self.studio = studio
        self.record = record
        self.lock = asyncio.Lock()
        self._attr_unique_id = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=record["name"],
            manufacturer="IR Studio 2.0",
        )

    @property
    def available(self):
        device = self.studio.blaster.get(self.record["device"])
        return (
            self.unique_id in self.studio.library.data["virtual"]
            and device is not None
            and bool(device.emitter)
            and self.studio.available(device)
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, CHANGED, self.async_write_ha_state)
        )
