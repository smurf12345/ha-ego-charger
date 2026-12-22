"""Setup screens."""
import asyncio

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.const import CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode

from .const import CONF_MODE, CONF_ONLY_EGO, DEFAULT_PORT, DOMAIN, MODE_BROKER, MODE_DIRECT

PORT = vol.All(NumberSelector(NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)), vol.Coerce(int))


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

    async def async_step_direct(self, user_input=None):
        errors = {}
        if user_input is not None:
            if await _port_free(user_input[CONF_PORT]):
                return self.async_create_entry(
                    title="EGO Charger", data={CONF_MODE: MODE_DIRECT, CONF_PORT: user_input[CONF_PORT]},
                    options={CONF_ONLY_EGO: user_input[CONF_ONLY_EGO]})
            errors[CONF_PORT] = "port_in_use"
        return self.async_show_form(step_id="direct", errors=errors, data_schema=self.add_suggested_values_to_schema(
            vol.Schema({vol.Required(CONF_PORT, default=DEFAULT_PORT): PORT,
                        vol.Required(CONF_ONLY_EGO, default=True): bool}), user_input))

    async def async_step_broker(self, user_input=None):
        if not self.hass.config_entries.async_loaded_entries("mqtt"):
            return self.async_abort(reason="mqtt_missing")
        if user_input is not None:
            return self.async_create_entry(title="EGO Charger", data={CONF_MODE: MODE_BROKER}, options=user_input)
        return self.async_show_form(step_id="broker", data_schema=vol.Schema(
            {vol.Required(CONF_ONLY_EGO, default=True): bool}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EgoOptionsFlow()


class EgoOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_ONLY_EGO, default=self.config_entry.options.get(CONF_ONLY_EGO, True)): bool}))
