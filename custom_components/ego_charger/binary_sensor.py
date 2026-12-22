"""Yes/no sensors for chargers."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass as D, BinarySensorEntity
from homeassistant.const import EntityCategory

from .entity import EgoEntity, add_when_seen

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    add_when_seen(hass, entry, async_add_entities, lambda kind, ident: [
        cls(entry.runtime_data, kind, ident, cls.key) for cls in (Present, Charging, Problem, Connected)]
        if kind == "charger" else [])


class _Live(EgoEntity, BinarySensorEntity):
    @property
    def available(self):
        return self.hub.connected(self.ident)

    def _state_is(self, state):
        s = self.hub.live(self.ident)
        return s["state"] == state if s else None


class Present(_Live):
    key = "battery_present"

    @property
    def is_on(self):
        return self.data["battery"] is not None


class Charging(_Live):
    key = "charging"
    _attr_device_class = D.BATTERY_CHARGING

    @property
    def is_on(self):
        return self._state_is("charging")


class Problem(_Live):
    key = "problem"
    _attr_device_class = D.PROBLEM

    @property
    def is_on(self):
        return self._state_is("error")


class Connected(EgoEntity, BinarySensorEntity):
    key = "connected"
    _attr_device_class = D.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self):
        return self.hub.connected(self.ident)
