"""Native switches backed by a pair of IR commands."""

from homeassistant.components.switch import SwitchEntity

from .mapped import MappedPower
from .virtual import setup_virtual

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    setup_virtual(entry, "switch", StudioSwitch, async_add_entities)


class StudioSwitch(MappedPower, SwitchEntity):
    """An optimistic IR switch."""

    # Use HA's single toggle while retaining the last successfully sent state.
    _attr_assumed_state = False
    _attr_is_on = False
