"""Register a single local IR Studio workspace."""

from homeassistant import config_entries

from .const import DOMAIN, NAME


class IRStudioConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up discovery using Home Assistant's MQTT broker."""

    async def async_step_user(self, user_input=None):
        """Confirm integration setup."""
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        if not self.hass.config_entries.async_entries("mqtt"):
            return self.async_abort(reason="mqtt_required")
        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=NAME, data={})
        return self.async_show_form(step_id="user")
