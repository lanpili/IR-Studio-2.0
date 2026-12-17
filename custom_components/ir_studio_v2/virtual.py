"""Shared identity, availability and one-emitter routing for virtual entities."""

import asyncio

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .groups import group_commands, name_key
from .runtime import CHANGED
from .signals import Signal

KINDS = (
    "climate",
    "thermal",
    "cover",
    "fan",
    "light",
    "media_player",
    "switch",
    "button",
    "remote",
    "custom",
)
REQUIRED_ACTIONS = {
    "cover": {"open", "close"},
    "switch": {"on", "off"},
    "fan": {"on", "off"},
    "light": {"on", "off"},
}


def setup_virtual(entry, kind, entity_type, async_add_entities):
    """Add persisted entities and accept new devices from the panel."""
    studio = entry.runtime_data

    @callback
    def add(key, record):
        async_add_entities([entity_type(studio, key, record)])

    kinds = (kind,) if isinstance(kind, str) else kind
    for name in kinds:
        studio.platforms[name] = add
    for key, record in studio.library.data["virtual"].items():
        if record["kind"] in kinds:
            add(key, record)


def mapped_actions(library, record):
    """Include legacy remotes bound directly to a group."""
    actions = list(record.get("actions", {}))
    if (
        record["kind"] in {"remote", "custom"}
        and record.get("group") in library["groups"]
    ):
        taken = {name_key(k) for k in actions}
        actions.extend(
            c["name"]
            for c in group_commands(library, record["group"]).values()
            if name_key(c["name"]) not in taken
        )
    return actions


def action_commands(library, record):
    group = record.get("group")
    names = {}
    if group in library["groups"]:
        prefix = library["groups"][group]
        for key, item in group_commands(library, group).items():
            names[name_key(item["name"])] = key
            names[name_key(f"{prefix}.{item['name']}")] = key
    return names | {
        name_key(action): key for action, key in record.get("actions", {}).items()
    }


class VirtualDevice(RestoreEntity):
    """Keep registry identifiers independent of names and physical devices."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_assumed_state = True

    def __init__(self, studio, key, record):
        self.studio = studio
        self.device_key = key
        self.initial_record = record
        self.lock = asyncio.Lock()
        self._attr_unique_id = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=record["name"],
            manufacturer="IR Studio 2.0",
        )

    @property
    def record(self):
        return self.studio.library.data["virtual"].get(
            self.device_key, self.initial_record
        )

    @property
    def available(self):
        device = self.studio.blaster.get(self.record["device"])
        return (
            self.device_key in self.studio.library.data["virtual"]
            and device is not None
            and bool(device.emitter)
            and self.studio.available(device)
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, CHANGED, self.refresh))

    @callback
    def refresh(self):
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self):
        if self.unique_id != self.device_key:
            return {}
        return {
            "ir_actions": mapped_actions(self.studio.library.data, self.record),
            "ir_studio_id": self.device_key,
            "ir_route": self.record["device"],
        }

    def mapping(self, action):
        return self.record.get("actions", {}).get(action)

    async def send_signal(self, signal, *, emitter=None):
        await self.studio.send(
            emitter or self.record["device"], Signal.from_dict(signal), self._context
        )

    async def send_command(self, command, *, emitter=None):
        saved = self.studio.library.data["commands"].get(command)
        if saved is None:
            raise HomeAssistantError("command_unavailable")
        await self.send_signal(saved["signal"], emitter=emitter)

    async def send_action(self, action):
        await self.send_command(self.mapping(action))

    def mapped_levels(self, prefix):
        result = {}
        for action in self.record.get("actions", {}):
            kind, sep, value = action.partition(":")
            if (
                sep
                and kind == prefix
                and value.isascii()
                and value.isdecimal()
                and 1 <= int(value) <= 100
            ):
                result[int(value)] = action
        return result
