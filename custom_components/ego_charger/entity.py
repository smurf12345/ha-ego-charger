"""Shared by all entities."""
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN


@callback
def add_when_seen(hass, entry, async_add, make):
    """Add make(kind, id) for everything known now and everything that turns up later."""
    hub = entry.runtime_data

    @callback
    def new(kind, ident):
        async_add(make(kind, ident))

    entry.async_on_unload(async_dispatcher_connect(hass, hub.signal_new, new))
    for c in hub.chargers:
        new("charger", c)
    for b in hub.batteries:
        new("battery", b)


class EgoEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub, kind, ident, key):
        self.hub, self.kind, self.ident = hub, kind, ident
        self._attr_unique_id = f"{ident}_{key}"
        self._attr_translation_key = key
        if kind == "charger":
            text = (hub.chargers[ident].get("status") or {}).get("charger_id") or ident
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, ident)}, manufacturer="EGO", model="CH7000" if text.startswith("XCH05") else None,
                name=f"EGO charger {text[-4:]}", serial_number=text)
        else:
            model = hub.batteries[ident]["model"]
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, "battery_" + ident)}, manufacturer="EGO", model=model,
                name=f"EGO battery {model or ''} {ident[-4:]}".replace("  ", " "), serial_number=ident)

    @property
    def data(self):
        return (self.hub.chargers if self.kind == "charger" else self.hub.batteries)[self.ident]

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self.hub.signal(self.kind, self.ident), self.async_write_ha_state))
