"""Native IR fans with mapped speed and oscillation commands."""

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.exceptions import HomeAssistantError

from .mapped import MappedPower
from .virtual import setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "fan", StudioFan, async_add_entities)


class StudioFan(MappedPower, FanEntity):
    _attr_percentage = None
    _attr_oscillating = None

    @property
    def supported_features(self):
        features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        if self.mapped_levels("speed"):
            features |= FanEntityFeature.SET_SPEED
        if self.mapping("oscillate_on") and self.mapping("oscillate_off"):
            features |= FanEntityFeature.OSCILLATE
        return features

    @property
    def speed_count(self):
        return len(self.mapped_levels("speed")) or 1

    @property
    def is_on(self):
        return self._attr_is_on

    @property
    def percentage(self):
        return 0 if self.is_on is False else self._attr_percentage

    async def _toggle_power(self, requested=None):
        # A relative power command must never be retried to reach an absolute state.
        async with self.lock:
            if requested is not None and self.is_on is requested:
                return
            await self.send_action("power_toggle")
            self._attr_is_on = (
                requested
                if requested is not None
                else (None if self.is_on is None else not self.is_on)
            )
            self.async_write_ha_state()

    async def async_toggle(self, **kwargs):
        if self.mapping("power_toggle"):
            await self._toggle_power()
        else:
            await super().async_toggle(**kwargs)

    async def async_turn_off(self, **kwargs):
        if not self.mapping("off") and self.mapping("power_toggle"):
            await self._toggle_power(False)
        else:
            await super().async_turn_off(**kwargs)

    async def async_turn_on(self, percentage=None, preset_mode=None, **kwargs):
        if percentage is None:
            if not self.mapping("on") and self.mapping("power_toggle"):
                await self._toggle_power(True)
            else:
                await super().async_turn_on(**kwargs)
        else:
            await self.async_set_percentage(percentage)

    async def async_set_percentage(self, percentage):
        if percentage == 0:
            await self.async_turn_off()
            return
        async with self.lock:
            levels = self.mapped_levels("speed")
            if not levels:
                raise HomeAssistantError("command_unavailable")
            target = min(levels, key=lambda value: (abs(value - percentage), value))
            await self.send_action(levels[target])
            self._attr_percentage = target
            self._attr_is_on = True
            self.async_write_ha_state()

    async def async_oscillate(self, oscillating):
        async with self.lock:
            await self.send_action("oscillate_on" if oscillating else "oscillate_off")
            self._attr_oscillating = oscillating
            self.async_write_ha_state()
