"""Native HA climate controls for downloaded full-state IR profiles."""

from homeassistant.components.climate import (
    ClimateEntityFeature,
    HVACMode,
    RestoreClimate,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

from .thermal import RelativeClimate
from .virtual import VirtualDevice, setup_virtual

PARALLEL_UPDATES = 0
FEATURES = (
    ClimateEntityFeature.TARGET_TEMPERATURE
    | ClimateEntityFeature.FAN_MODE
    | ClimateEntityFeature.TURN_ON
    | ClimateEntityFeature.TURN_OFF
)


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "climate", StudioClimate, async_add_entities)
    setup_virtual(entry, "thermal", RelativeClimate, async_add_entities)


class StudioClimate(VirtualDevice, RestoreClimate):
    """Optimistic controls with sparse, profile-defined modes, speeds and swing."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_mode = HVACMode.OFF
    _attr_fan_mode = None
    _attr_swing_mode = None

    def __init__(self, studio, key, record):
        super().__init__(studio, key, record)
        self._profile = None
        self.last_mode = None
        self.update_profile()

    @callback
    def refresh(self):
        self.update_profile()
        super().refresh()

    @callback
    def update_profile(self):
        if self._profile is (
            profile := self.studio.catalogs.get(self.record["catalog"])
        ):
            return
        if profile is None:
            return
        self._profile = profile
        self._attr_min_temp = profile["min"]
        self._attr_max_temp = profile["max"]
        self._attr_target_temperature_step = profile["step"]
        self._attr_hvac_modes = [
            HVACMode.OFF,
            *(HVACMode(mode) for mode in profile["modes"]),
        ]
        self._attr_fan_modes = profile["fans"]
        self._attr_swing_modes = profile.get("swings", [])
        self._attr_supported_features = FEATURES
        if self._attr_swing_modes:
            self._attr_supported_features |= ClimateEntityFeature.SWING_MODE
        if self.hvac_mode not in self.hvac_modes:
            self._attr_hvac_mode = HVACMode.OFF
        if self.last_mode not in self.hvac_modes[1:]:
            self.last_mode = self.hvac_modes[1]
        self._attr_fan_mode = (
            self.fan_mode if self.fan_mode in self.fan_modes else self.fan_modes[0]
        )
        self._attr_swing_mode = (
            self.swing_mode
            if self.swing_mode in self._attr_swing_modes
            else next(iter(self._attr_swing_modes), None)
        )
        if not self.valid_temp(self.native_target_temperature):
            self._attr_native_target_temperature = self.min_temp

    @property
    def available(self):
        return self.record["catalog"] in self.studio.catalogs and super().available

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
            if (swing := state.attributes.get("swing_mode")) in self._attr_swing_modes:
                self._attr_swing_mode = swing
        if (data := await self.async_get_last_climate_data()) is not None:
            if self.valid_temp(data.native_target_temperature):
                self._attr_native_target_temperature = data.native_target_temperature

    @property
    def extra_state_attributes(self):
        return {**super().extra_state_attributes, "last_hvac_mode": self.last_mode}

    def valid_temp(self, value):
        return type(value) in (int, float) and self.min_temp <= value <= self.max_temp

    async def apply(self, mode=None, fan=None, temperature=None, swing=None):
        async with self.lock:
            self.update_profile()
            active = self.hvac_mode if mode is None else mode
            next_fan = self.fan_mode if fan is None else fan
            next_temp = (
                self.native_target_temperature if temperature is None else temperature
            )
            next_swing = self.swing_mode if swing is None else swing
            if (
                active not in self.hvac_modes
                or next_fan not in self.fan_modes
                or not self.valid_temp(next_temp)
                or (swing is not None and swing not in self._attr_swing_modes)
            ):
                raise HomeAssistantError("unsupported_climate_state")
            if active == HVACMode.OFF:
                if mode is not None:
                    await self.send_signal(self._profile["off"])
            else:
                table = self._profile["commands"][active]
                if next_fan not in table:
                    if fan is not None:
                        raise HomeAssistantError("unsupported_climate_state")
                    next_fan = next(iter(table))
                temperatures = table[next_fan]
                if self._attr_swing_modes:
                    if next_swing not in temperatures:
                        if swing is not None:
                            raise HomeAssistantError("unsupported_climate_state")
                        next_swing = next(iter(temperatures))
                    temperatures = temperatures[next_swing]
                target = min(
                    temperatures,
                    key=lambda value: (abs(float(value) - next_temp), -float(value)),
                )
                await self.send_signal(temperatures[target])
                next_temp = float(target)
                self.last_mode = active
            self._attr_hvac_mode = active
            self._attr_fan_mode = next_fan
            self._attr_native_target_temperature = next_temp
            self._attr_swing_mode = next_swing
            self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode):
        await self.apply(mode=hvac_mode)

    async def async_set_temperature(self, **kwargs):
        await self.apply(
            mode=kwargs.get("hvac_mode"), temperature=kwargs.get(ATTR_TEMPERATURE)
        )

    async def async_set_fan_mode(self, fan_mode):
        await self.apply(fan=fan_mode)

    async def async_set_swing_mode(self, swing_mode):
        await self.apply(swing=swing_mode)

    async def async_turn_on(self):
        await self.apply(mode=self.last_mode)

    async def async_turn_off(self):
        await self.apply(mode=HVACMode.OFF)
