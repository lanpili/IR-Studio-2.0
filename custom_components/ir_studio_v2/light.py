"""Native IR lights with optional mapped brightness levels."""

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity

from .mapped import MappedPower
from .virtual import setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "light", StudioLight, async_add_entities)


class StudioLight(MappedPower, LightEntity):
    _attr_brightness = None

    @property
    def color_mode(self):
        return (
            ColorMode.BRIGHTNESS
            if self.mapped_levels("brightness")
            else ColorMode.ONOFF
        )

    @property
    def supported_color_modes(self):
        return {self.color_mode}

    async def async_turn_on(self, **kwargs):
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        async with self.lock:
            levels = self.mapped_levels("brightness")
            if brightness is not None and levels:
                target = min(
                    levels,
                    key=lambda value: (abs(value - brightness * 100 / 255), value),
                )
                await self.send_action(levels[target])
                self._attr_brightness = round(target * 255 / 100)
            else:
                await self.send_action("on")
            self._attr_is_on = True
            self.async_write_ha_state()
