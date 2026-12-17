"""Relative climate control. Calibration describes observed settings, never sends IR."""

import asyncio
from math import isfinite

from homeassistant.components.climate import ClimateEntity, HVACMode
from homeassistant.components.climate import ClimateEntityFeature as Feature
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import DOMAIN
from .signals import Signal
from .virtual import VirtualDevice

STEPS = {"temperature_up": 1, "temperature_down": -1, "fan_up": 1, "fan_down": -1}
MAX_BURST = 10
# HA HomeKit Bridge accepts named levels only for its rotation characteristic.
LEVELS = {"low": "1", "medium": "5", "high": "10"}


def need(condition):
    if not condition:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="calibrate_first"
        )


class RelativeClimate(VirtualDevice, ClimateEntity):
    """Single climate entity shared by HA services, card and HomeKit."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 1
    _attr_max_temp = 37
    _attr_target_temperature_step = 1

    def __init__(self, studio, key, record):
        super().__init__(studio, key, record)
        self.bound = None
        self.unsubscribe = None
        self.last_send = 0
        self.reset()

        self.configure_modes()

    def configure_modes(self):
        self.cool_mode = (
            HVACMode.COOL if self.record.get("homekit_modes") else HVACMode.FAN_ONLY
        )
        modes = [HVACMode.OFF, self.cool_mode, HVACMode.HEAT]
        if self.record.get("homekit_modes") and self.mapping("auto"):
            modes.append(HVACMode.AUTO)
        self._attr_hvac_modes = modes

    @property
    def extra_state_attributes(self):
        return {**super().extra_state_attributes, "estimated_fan_level": self.level}

    def set_level(self, value):
        self.level = int(value) if value and value != "auto" else None
        if self.level is None:
            self._attr_fan_mode = value
        else:
            self._attr_fan_mode = (
                "low" if self.level <= 3 else "medium" if self.level <= 7 else "high"
            )

    def reset(self):
        self._attr_hvac_mode = None
        self._attr_native_target_temperature = None
        self.set_level(None)
        self._attr_swing_mode = None
        self._attr_preset_mode = None
        self.before_auto = None
        self.resume = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.studio.thermal[self.device_key] = self
        self.async_on_remove(self.detach)
        self.configure()

    @callback
    def detach(self):
        self.studio.thermal.pop(self.device_key, None)
        if self.unsubscribe:
            self.unsubscribe()

    @callback
    def configure(self):
        if self.bound == self.record:
            return
        self.bound = self.record
        self.reset()
        self.configure_modes()
        self._attr_supported_features = (
            Feature.TARGET_TEMPERATURE
            | Feature.FAN_MODE
            | Feature.TURN_ON
            | Feature.TURN_OFF
        )
        self._attr_fan_modes = ["−", "+", *LEVELS, *map(str, range(1, 11))]
        if self.mapping("auto"):
            self._attr_fan_modes = ["auto", *self._attr_fan_modes]
        self._attr_swing_modes = None
        self._attr_preset_modes = None
        if self.mapping("oscillate_toggle"):
            self._attr_swing_modes = ["off", "on"]
            self._attr_supported_features |= Feature.SWING_MODE
        if self.mapping("night_toggle"):
            self._attr_preset_modes = ["none", "sleep"]
            self._attr_supported_features |= Feature.PRESET_MODE
        if self.unsubscribe:
            self.unsubscribe()
            self.unsubscribe = None
        if sensor := self.record.get("sensor"):
            self.unsubscribe = async_track_state_change_event(
                self.hass, [sensor], self.sensor_changed
            )
        self.read_sensor()

    @callback
    def refresh(self):
        self.configure()
        if not self.available:
            self.reset()
        super().refresh()

    @callback
    def sensor_changed(self, event):
        self.read_sensor()
        self.async_write_ha_state()

    def read_sensor(self):
        self._attr_native_current_temperature = None
        if (sensor := self.record.get("sensor")) and (
            state := self.hass.states.get(sensor)
        ):
            unit = state.attributes.get("unit_of_measurement")
            if unit not in ("°C", "°F", "K"):
                return
            try:
                value = float(state.state)
            except ValueError:
                return
            if isfinite(value):
                self._attr_native_current_temperature = round(
                    TemperatureConverter.convert(
                        value, unit, UnitOfTemperature.CELSIUS
                    ),
                    2,
                )

    async def calibrate(self, data):
        async with self.lock:
            mode = HVACMode(data["mode"])
            if mode not in self.hvac_modes:
                raise ValueError("invalid_mode")
            self.before_auto = None
            self._attr_hvac_mode = mode
            self.resume = None
            self._attr_native_target_temperature = data.get("temperature")
            self.set_level("auto" if mode == HVACMode.AUTO else data.get("speed"))
            self._attr_swing_mode = data.get("swing")
            self._attr_preset_mode = data.get("night")
            self.async_write_ha_state()

    def observe(self, key):
        if key == "power_toggle":
            if self.hvac_mode == HVACMode.OFF:
                self._attr_hvac_mode = self.resume
            elif self.hvac_mode:
                self.resume = self.hvac_mode
                self._attr_hvac_mode = HVACMode.OFF
        elif key in ("cool", "heat"):
            if self.hvac_mode == HVACMode.AUTO:
                self.set_level(None)
            self._attr_hvac_mode = self.cool_mode if key == "cool" else HVACMode.HEAT
        elif key == "auto":
            if HVACMode.AUTO in self.hvac_modes and self.hvac_mode != HVACMode.AUTO:
                self.before_auto = (
                    self.hvac_mode if self.hvac_mode != HVACMode.OFF else None
                )
                self._attr_hvac_mode = HVACMode.AUTO
            self.set_level("auto")
        elif key == "night_toggle" and self.preset_mode:
            self._attr_preset_mode = "none" if self.preset_mode == "sleep" else "sleep"
        elif key == "oscillate_toggle" and self.swing_mode:
            self._attr_swing_mode = "off" if self.swing_mode == "on" else "on"
        elif key in ("fan_up", "fan_down"):
            if self.hvac_mode == HVACMode.AUTO:
                self._attr_hvac_mode = self.before_auto
            self.set_level(
                max(1, min(10, self.level + STEPS[key])) if self.level else None
            )
        elif key in ("temperature_up", "temperature_down"):
            if self.native_target_temperature is not None:
                self._attr_native_target_temperature = max(
                    1, min(37, self.native_target_temperature + STEPS[key])
                )
            if self.record.get("heat_step") and key == "temperature_up":
                self._attr_hvac_mode = HVACMode.HEAT

    async def execute(self, keys, context):
        record = self.record
        route = self.studio.route(self.device_key)
        if len(keys) > MAX_BURST:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="burst_limit"
            )
        result = None
        for key in keys:
            delay = self.last_send + 0.45 - self.hass.loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            if (
                route.is_set()
                or self.record != record
                or not self.available
                or self.studio.thermal.get(self.device_key) is not self
            ):
                raise HomeAssistantError("device_unavailable")
            command = self.studio.library.data["commands"].get(self.mapping(key))
            if not command:
                raise HomeAssistantError("command_unavailable")
            try:
                result = await self.studio.send(
                    record["device"], Signal.from_dict(command["signal"]), context
                )
            except (Exception, asyncio.CancelledError):
                self.reset()
                self.async_write_ha_state()
                raise
            self.last_send = self.hass.loop.time()
            if self.record != record or route.is_set() or not self.available:
                raise HomeAssistantError("device_unavailable")
            self.observe(key)
            self.async_write_ha_state()
        return result

    async def press(self, key, context):
        record = self.record
        async with self.lock:
            need(record == self.record)
            return await self.execute([key], context)

    def mode_keys(self, mode):
        need(self.hvac_mode is not None)
        if self.hvac_mode == mode:
            return []
        if mode == HVACMode.OFF:
            return ["power_toggle"]
        keys = ["power_toggle"] if self.hvac_mode == HVACMode.OFF else []
        if keys and self.resume == mode:
            return keys
        if mode == self.cool_mode:
            return keys + ["cool"]
        if mode == HVACMode.AUTO and mode in self.hvac_modes:
            return keys + ["auto"]
        need(mode == HVACMode.HEAT)
        if self.mapping("heat"):
            return keys + ["heat"]
        need(
            self.record.get("heat_step")
            and self.native_target_temperature is not None
            and self.native_target_temperature < 37
        )
        return keys + ["temperature_up"]

    async def async_set_hvac_mode(self, hvac_mode):
        async with self.lock:
            await self.execute(self.mode_keys(hvac_mode), self._context)

    async def async_turn_off(self):
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_turn_on(self):
        async with self.lock:
            need(self.hvac_mode is not None)
            if self.hvac_mode == HVACMode.OFF:
                await self.execute(["power_toggle"], self._context)

    async def async_set_temperature(self, **kwargs):
        async with self.lock:
            target = round(kwargs[ATTR_TEMPERATURE])
            current = self.native_target_temperature
            need(
                current is not None
                and 1 <= target <= 37
                and kwargs.get("hvac_mode", self.hvac_mode) == HVACMode.HEAT
            )
            keys = self.mode_keys(HVACMode.HEAT)
            delta = target - current - keys.count("temperature_up")
            await self.execute(
                keys
                + ["temperature_up" if delta > 0 else "temperature_down"] * abs(delta),
                self._context,
            )

    async def async_set_fan_mode(self, fan_mode):
        async with self.lock:
            need(self.hvac_mode not in (None, HVACMode.OFF))
            if fan_mode == self.fan_mode:
                return
            if fan_mode == "auto":
                await self.execute(["auto"], self._context)
                return
            if fan_mode in ("−", "+"):
                await self.execute(
                    ["fan_up" if fan_mode == "+" else "fan_down"], self._context
                )
                return
            need(self.level and fan_mode in self.fan_modes)
            delta = int(LEVELS.get(fan_mode, fan_mode)) - self.level
            await self.execute(
                ["fan_up" if delta > 0 else "fan_down"] * abs(delta), self._context
            )

    async def async_set_swing_mode(self, swing_mode):
        async with self.lock:
            need(self.swing_mode and self.hvac_mode not in (None, HVACMode.OFF))
            if swing_mode != self.swing_mode:
                await self.execute(["oscillate_toggle"], self._context)

    async def async_set_preset_mode(self, preset_mode):
        async with self.lock:
            need(self.preset_mode and self.hvac_mode not in (None, HVACMode.OFF))
            if preset_mode != self.preset_mode:
                await self.execute(["night_toggle"], self._context)
