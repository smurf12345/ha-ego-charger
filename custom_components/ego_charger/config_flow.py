"""Setup screens."""
import asyncio
import re

import voluptuous as vol

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigEntryState, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode

from .const import CONF_ID_PREFIX, CONF_MODE, DEFAULT_ID_PREFIX, DEFAULT_PORT, DOMAIN, MODE_BROKER, MODE_DIRECT

PORT = vol.All(NumberSelector(NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)), vol.Coerce(int))
# No default here: the frontend leaves a cleared field out, and a default would silently fill it in again.
ID_PREFIX = {vol.Optional(CONF_ID_PREFIX): str}


def _id_options(user_input, errors):
    """Blank or missing accepts every ID."""
    prefix = user_input.get(CONF_ID_PREFIX, "").strip().upper()
    if not re.fullmatch(r"[0-9A-Z._-]*", prefix):
        errors[CONF_ID_PREFIX] = "bad_id"
    return {CONF_ID_PREFIX: prefix}


async def _port_free(port):
    try:
        server = await asyncio.start_server(lambda r, w: w.close(), None, port)
    except OSError:
        return False
    server.close()
    await server.wait_closed()
    return True


class EgoConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id="user", menu_options=[MODE_DIRECT, MODE_BROKER])

    async def async_step_reconfigure(self, user_input=None):
        """Change the way of connecting. The saved chargers and batteries stay."""
        return self.async_show_menu(step_id="reconfigure", menu_options=[MODE_DIRECT, MODE_BROKER])

    def _current(self):
        """What to show in the form: the present settings, or the defaults for a new setup."""
        if self.source != SOURCE_RECONFIGURE:
            return {CONF_ID_PREFIX: DEFAULT_ID_PREFIX}
        entry = self._get_reconfigure_entry()
        return {CONF_ID_PREFIX: DEFAULT_ID_PREFIX, **entry.data, **entry.options}

    def _save(self, data, options):
        if self.source != SOURCE_RECONFIGURE:
            return self.async_create_entry(title="EGO Charger", data=data, options=options)
        entry = self._get_reconfigure_entry()
        result = self.async_update_and_abort(entry, data=data, options=options)
        if entry.state is not ConfigEntryState.LOADED:  # otherwise the update itself reloads it
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return result

    async def async_step_direct(self, user_input=None):
        errors = {}
        if user_input is not None:
            options = _id_options(user_input, errors)
            ours = self._current().get(CONF_PORT)  # we may be listening on it ourselves
            if user_input[CONF_PORT] != ours and not await _port_free(user_input[CONF_PORT]):
                errors[CONF_PORT] = "port_in_use"
            if not errors:
                return self._save({CONF_MODE: MODE_DIRECT, CONF_PORT: user_input[CONF_PORT]}, options)
        return self.async_show_form(step_id="direct", errors=errors, data_schema=self.add_suggested_values_to_schema(
            vol.Schema({vol.Required(CONF_PORT, default=DEFAULT_PORT): PORT, **ID_PREFIX}),
            self._current() if user_input is None else user_input))

    async def async_step_broker(self, user_input=None):
        if not self.hass.config_entries.async_loaded_entries("mqtt"):
            return self.async_abort(reason="mqtt_missing")
        errors = {}
        if user_input is not None:
            options = _id_options(user_input, errors)
            if not errors:
                return self._save({CONF_MODE: MODE_BROKER}, options)
        return self.async_show_form(step_id="broker", errors=errors, data_schema=self.add_suggested_values_to_schema(
            vol.Schema(ID_PREFIX), self._current() if user_input is None else user_input))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EgoOptionsFlow()


class EgoOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            options = _id_options(user_input, errors)
            if not errors:
                return self.async_create_entry(data=options)
        now = {CONF_ID_PREFIX: self.config_entry.options.get(CONF_ID_PREFIX, DEFAULT_ID_PREFIX)}
        return self.async_show_form(step_id="init", errors=errors, data_schema=self.add_suggested_values_to_schema(
            vol.Schema(ID_PREFIX), now if user_input is None else user_input))
