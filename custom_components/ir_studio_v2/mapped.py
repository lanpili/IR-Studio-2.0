"""Shared optimistic power behavior for native virtual entities."""

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.exceptions import HomeAssistantError

from .signals import Signal
from .virtual import VirtualDevice


class MappedPower(VirtualDevice):
    _attr_is_on = None

    @property
    def is_on(self):
        """Read the last sent value without caching the initial unknown state."""
        return self._attr_is_on

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None and state.state in (
            STATE_ON,
            STATE_OFF,
        ):
            self._attr_is_on = state.state == STATE_ON

        self.studio.power_entities[self.device_key] = self
        self.async_on_remove(
            lambda: self.studio.power_entities.pop(self.device_key, None)
        )

    async def press_power(self, action, context):
        """Serialize native, card and optional button commands on the same entity."""
        record = self.record
        async with self.lock:
            command = self.studio.library.data["commands"].get(self.mapping(action))
            if not command or self.record != record:
                raise HomeAssistantError("command_unavailable")
            result = await self.studio.send(
                record["device"], Signal.from_dict(command["signal"]), context
            )
            if (
                self.record == record
                and self.studio.power_entities.get(self.device_key) is self
            ):
                self._attr_is_on = action == "on"
                self.async_write_ha_state()
            return result

    async def async_turn_on(self, **kwargs):
        await self.press_power("on", self._context)

    async def async_turn_off(self, **kwargs):
        await self.press_power("off", self._context)
