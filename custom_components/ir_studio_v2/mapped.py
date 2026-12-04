"""Shared optimistic power behavior for native virtual entities."""

from homeassistant.const import STATE_OFF, STATE_ON

from .virtual import VirtualDevice


class MappedPower(VirtualDevice):
    _attr_is_on = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None and state.state in (
            STATE_ON,
            STATE_OFF,
        ):
            self._attr_is_on = state.state == STATE_ON

    async def async_turn_on(self, **kwargs):
        async with self.lock:
            await self.send_action("on")
            self._attr_is_on = True
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        async with self.lock:
            await self.send_action("off")
            self._attr_is_on = False
            self.async_write_ha_state()
