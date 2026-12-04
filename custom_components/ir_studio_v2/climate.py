"""Native HA climate entity backed by a full-state IR profile."""

from math import floor

from homeassistant.components.climate import (
    ClimateEntityFeature,
    HVACMode,
    RestoreClimate,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .library import temperature_key
from .signals import Signal
from .virtual import VirtualDevice, setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "climate", StudioClimate, async_add_entities)


class StudioClimate(VirtualDevice, RestoreClimate):
    """Expose a catalog as an optimistic air conditioner."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, studio, key, record):
        super().__init__(studio, key, record)
        self.catalog = studio.catalogs[record["catalog"]]
        self._attr_min_temp = self.catalog["min"]
        self._attr_max_temp = self.catalog["max"]
        self._attr_target_temperature_step = self.catalog["step"]
        self._attr_hvac_modes = [HVACMode.OFF] + [
            HVACMode(mode) for mode in self.catalog["modes"]
        ]
        self._attr_fan_modes = self.catalog["fans"]
        self._attr_hvac_mode = HVACMode.OFF
        self.last_mode = self._attr_hvac_modes[1]
        self._attr_fan_mode = self._attr_fan_modes[0]
        self._attr_native_target_temperature = self.min_temp

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None:
            if state.state in self.hvac_modes:
                self._attr_hvac_mode = HVACMode(state.state)
            mode = state.attributes.get("last_hvac_mode")
            if mode in self.hvac_modes[1:]:
                self.last_mode = HVACMode(mode)
            if (fan := state.attributes.get("fan_mode")) in self.fan_modes:
                self._attr_fan_mode = fan
        if (data := await self.async_get_last_climate_data()) is not None:
            temp = data.native_target_temperature
            if type(temp) in (int, float) and self.valid_temp(temp):
                self._attr_native_target_temperature = temp

    @property
    def extra_state_attributes(self):
        return {"last_hvac_mode": self.last_mode}

    def valid_temp(self, value):
        return self.min_temp <= value <= self.max_temp and (
            (value - self.min_temp) % self.target_temperature_step == 0
        )

    async def apply(self, mode=None, fan=None, temperature=None):
        async with self.lock:
            next_mode = self.hvac_mode if mode is None else mode
            next_fan = self.fan_mode if fan is None else fan
            next_temp = (
                self.native_target_temperature if temperature is None else temperature
            )
            if (
                next_mode not in self.hvac_modes
                or next_fan not in self.fan_modes
                or not self.min_temp <= next_temp <= self.max_temp
            ):
                raise HomeAssistantError("unsupported_climate_state")
            step = self.target_temperature_step
            next_temp = (
                self.min_temp + floor((next_temp - self.min_temp) / step + 0.5) * step
            )
            if next_mode == HVACMode.OFF:
                if mode is not None:
                    await self.studio.send(
                        self.record["device"],
                        Signal.from_dict(self.catalog["off"]),
                        self._context,
                    )
            else:
                code = self.catalog["commands"][next_mode][next_fan][
                    temperature_key(next_temp)
                ]
                await self.studio.send(
                    self.record["device"], Signal.from_dict(code), self._context
                )
                self.last_mode = next_mode
            self._attr_hvac_mode = next_mode
            self._attr_fan_mode = next_fan
            self._attr_native_target_temperature = next_temp
            self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode):
        await self.apply(mode=hvac_mode)

    async def async_set_temperature(self, **kwargs):
        await self.apply(
            mode=kwargs.get("hvac_mode"), temperature=kwargs.get(ATTR_TEMPERATURE)
        )

    async def async_set_fan_mode(self, fan_mode):
        await self.apply(fan=fan_mode)

    async def async_turn_on(self):
        await self.apply(mode=self.last_mode)

    async def async_turn_off(self):
        await self.apply(mode=HVACMode.OFF)
