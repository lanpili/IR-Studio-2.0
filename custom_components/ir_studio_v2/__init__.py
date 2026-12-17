"""Set up IR Studio 2.0 without sharing any old integration state."""

from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError

from . import api
from .const import DOMAIN, PLATFORMS, VERSION
from .library import Library
from .runtime import Studio

type IRStudioEntry = ConfigEntry[Studio]


async def async_setup(hass, config):
    await api.register(hass)
    return True


async def async_setup_entry(hass, entry: IRStudioEntry):
    studio = entry.runtime_data = Studio(hass, entry)
    try:
        await studio.prepare()
    except HomeAssistantError as err:
        raise ConfigEntryNotReady(str(err)) from err
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await studio.start()
    api.add_panel(hass)
    return True


async def async_unload_entry(hass, entry: IRStudioEntry):
    await entry.runtime_data.stop()
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    frontend.remove_extra_js_url(hass, f"{api.STATIC}/remote.js?v={VERSION}")
    frontend.async_remove_panel(hass, DOMAIN)
    return True


async def async_remove_entry(hass, entry: IRStudioEntry):
    await Library(hass).store.async_remove()


async def async_remove_config_entry_device(hass, entry: IRStudioEntry, device):
    for domain, key in device.identifiers:
        if domain == DOMAIN:
            await entry.runtime_data.remove_device(key)
            return True
    return False
