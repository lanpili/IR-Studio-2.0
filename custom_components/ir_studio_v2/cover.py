"""Native HA curtain entity for discrete open, close and optional stop codes."""

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.exceptions import HomeAssistantError

from .signals import Signal
from .virtual import VirtualDevice, setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "cover", StudioCover, async_add_entities)


class StudioCover(VirtualDevice, CoverEntity):
    """An optimistic curtain without position feedback."""

    _attr_device_class = CoverDeviceClass.CURTAIN
    _attr_is_closed = None

    def __init__(self, studio, key, record):
        super().__init__(studio, key, record)
        self._attr_supported_features = (
            CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
        )
        if "stop" in record["actions"]:
            self._attr_supported_features |= CoverEntityFeature.STOP

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None and state.state in (
            "open",
            "closed",
        ):
            self._attr_is_closed = state.state == "closed"

    async def move(self, action):
        async with self.lock:
            command = self.record["actions"].get(action)
            saved = self.studio.library.data["commands"].get(command)
            if saved is None:
                raise HomeAssistantError("command_unavailable")
            await self.studio.send(
                self.record["device"], Signal.from_dict(saved["signal"]), self._context
            )
            self._attr_is_closed = {"open": False, "close": True, "stop": None}[action]
            self.async_write_ha_state()

    async def async_open_cover(self, **kwargs):
        await self.move("open")

    async def async_close_cover(self, **kwargs):
        await self.move("close")

    async def async_stop_cover(self, **kwargs):
        await self.move("stop")
