"""Native remotes with unrestricted named command mappings."""

import asyncio

from homeassistant.components.remote import RemoteEntity
from homeassistant.components.remote.const import ATTR_DELAY_SECS, ATTR_NUM_REPEATS
from homeassistant.exceptions import HomeAssistantError

from .groups import name_key
from .mapped import MappedPower
from .virtual import action_commands, setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, ("remote", "custom"), StudioRemote, async_add_entities)


class StudioRemote(MappedPower, RemoteEntity):
    """Resolve named actions inside this device and send them to one blaster."""

    @property
    def assumed_state(self):
        return not (self.mapping("on") and self.mapping("off"))

    async def async_send_command(self, command, **kwargs):
        route = self.studio.route(self.device_key)
        async with self.lock:
            if (
                route.is_set()
                or self.device_key not in self.studio.library.data["virtual"]
            ):
                raise HomeAssistantError("emitter_changed")
            record = self.record
            mappings = action_commands(self.studio.library.data, record)
            targets = [mappings.get(name_key(value)) for value in command]
            if not targets or any(value is None for value in targets):
                raise HomeAssistantError("command_unavailable")
            repeat = kwargs.get(ATTR_NUM_REPEATS, 1)
            delay = kwargs.get(ATTR_DELAY_SECS, 0.4)
            if (
                not 1 <= repeat <= 20
                or not 0 <= delay <= 10
                or repeat * len(targets) > 100
            ):
                raise HomeAssistantError("invalid_signal")
            for index, key in enumerate(targets * repeat):
                if index and delay:
                    try:
                        async with asyncio.timeout(delay):
                            await route.wait()
                    except TimeoutError:
                        pass
                if route.is_set():
                    raise HomeAssistantError("emitter_changed")
                await self.send_command(key, emitter=record["device"])
