"""Native HA curtain entity for discrete open, close and optional stop codes."""

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)

from .virtual import VirtualDevice, setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "cover", StudioCover, async_add_entities)


class StudioCover(VirtualDevice, CoverEntity):
    """An optimistic curtain without position feedback."""

    _attr_is_closed = None

    @property
    def device_class(self):
        return (
            CoverDeviceClass.BLIND
            if self.record.get("subtype") == "blind"
            else CoverDeviceClass.CURTAIN
        )

    @property
    def supported_features(self):
        features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
        return features | CoverEntityFeature.STOP if self.mapping("stop") else features

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None and state.state in (
            "open",
            "closed",
        ):
            self._attr_is_closed = state.state == "closed"

    async def move(self, action):
        async with self.lock:
            await self.send_action(action)
            self._attr_is_closed = {"open": False, "close": True, "stop": None}[action]
            self.async_write_ha_state()

    async def async_open_cover(self, **kwargs):
        await self.move("open")

    async def async_close_cover(self, **kwargs):
        await self.move("close")

    async def async_stop_cover(self, **kwargs):
        await self.move("stop")
