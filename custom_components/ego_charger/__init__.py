"""EGO Charger: local monitoring for EGO Power+ chargers with Wi-Fi."""
from functools import partial
import os

from homeassistant.const import CONF_PORT, Platform
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_MODE, DOMAIN, MODE_BROKER
from .hub import Hub

PLATFORMS = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]


async def async_setup_entry(hass, entry):
    hub = entry.runtime_data = Hub(hass, entry)
    if entry.data[CONF_MODE] == MODE_BROKER:
        from homeassistant.components import mqtt

        from .mqtt_source import BrokerSource
        if not await mqtt.async_wait_for_mqtt_client(hass):
            raise ConfigEntryNotReady("The MQTT integration is not ready")
        source, start = (s := BrokerSource(hass, hub.accept, hub.message)), s.start
    else:
        from .certificate import context
        from .listener import ChargerListener
        ctx = await hass.async_add_executor_job(context, hass.config.path(".storage"))
        source = ChargerListener(hub.accept, hub.message, ctx)
        start = partial(source.start, entry.data[CONF_PORT])
    await hub.load()
    hub.source = source
    # Entities first, so nothing a charger says right away is missed.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    try:
        await start()
    except OSError as e:
        await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        await hub.stop()
        raise ConfigEntryNotReady(f"Cannot listen on port {entry.data[CONF_PORT]}: {e.strerror}") from e
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.stop()
    return ok


async def async_remove_entry(hass, entry):
    from homeassistant.helpers.storage import Store
    from .certificate import FILES
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()

    def remove():
        for name in FILES:
            if os.path.exists(path := hass.config.path(".storage", name)):
                os.remove(path)

    await hass.async_add_executor_job(remove)


async def async_remove_config_entry_device(hass, entry, device):
    """Let people delete a charger or battery they no longer have; it comes back if it reports again."""
    hub = entry.runtime_data
    for domain, ident in device.identifiers:
        if domain == DOMAIN:
            hub.chargers.pop(ident, None)
            battery = ident.removeprefix("battery_")
            hub.batteries.pop(battery, None)
            for c in hub.chargers.values():
                if c["battery"] == battery:
                    c["battery"] = None
    return True
