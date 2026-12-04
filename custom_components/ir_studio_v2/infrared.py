"""Expose Zigbee2MQTT devices as Home Assistant Infrared entities."""

from homeassistant.components.infrared import (
    InfraredEmitterEntity,
    InfraredReceivedSignal,
    InfraredReceiverEntity,
)
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN
from .runtime import CHANGED

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    """Register a callback for new Zigbee2MQTT devices."""
    studio = entry.runtime_data

    @callback
    def add(device):
        new = []
        for role, supported, entity_type in (
            ("emitter", device.emitter, StudioEmitter),
            ("receiver", device.receiver, StudioReceiver),
        ):
            if supported and role not in device.entities:
                entity = device.entities[role] = entity_type(studio, device, role)
                new.append(entity)
        if new:
            async_add_entities(new)

    studio.platforms["infrared"] = add


class StudioInfrared:
    """Common identity and availability for the two native IR roles."""

    _attr_has_entity_name = True

    def __init__(self, studio, device, role):
        self.studio = studio
        self.device = device
        self.role = role
        self._attr_unique_id = f"{device.key}_{role}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device.key)})

    @property
    def available(self):
        supported = (
            self.device.emitter if self.role == "emitter" else self.device.receiver
        )
        return bool(supported) and self.studio.available(self.device)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, CHANGED, self.refresh))
        self.async_on_remove(self.release)

    @callback
    def refresh(self):
        self.async_write_ha_state()

    @callback
    def release(self):
        if self.device.entities.get(self.role) is self:
            self.device.entities.pop(self.role)


class StudioEmitter(StudioInfrared, InfraredEmitterEntity):
    """Transmit using HA's native Infrared command contract."""

    async def async_send_command(self, command):
        await self.studio.transmit(self.device, command)


class StudioReceiver(StudioInfrared, InfraredReceiverEntity):
    """Make received timings available to native HA consumers."""

    @callback
    def receive(self, signal):
        if self.hass is not None and self.entity_id is not None:
            self._handle_received_signal(
                InfraredReceivedSignal(signal.get_raw_timings(), signal.modulation)
            )
