"""Battery inserted and charge finished, for automations."""
from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import EVENT_FINISHED, EVENT_INSERTED
from .entity import EgoEntity, add_when_seen

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    add_when_seen(hass, entry, async_add_entities, lambda kind, ident: [
        Activity(entry.runtime_data, kind, ident, "activity")] if kind == "charger" else [])


class Activity(EgoEntity, EventEntity):
    _attr_event_types = [EVENT_INSERTED, EVENT_FINISHED]

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, self.hub.signal("event", self.ident), self._fire))

    @callback
    def _fire(self, kind, data):
        self._trigger_event(kind, data)
        self.async_write_ha_state()
