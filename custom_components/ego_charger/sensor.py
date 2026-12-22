"""Sensors for chargers and batteries."""
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass as D, SensorEntity, SensorEntityDescription, SensorStateClass as S)
from homeassistant.const import (
    PERCENTAGE, EntityCategory, UnitOfElectricCurrent, UnitOfElectricPotential, UnitOfPower,
    UnitOfTemperature, UnitOfTime)
from homeassistant.util import dt as dt_util

from .entity import EgoEntity, add_when_seen

AH = "Ah"
DIAG = EntityCategory.DIAGNOSTIC
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class Desc(SensorEntityDescription):
    value: Callable  # gets (hub, id, stored data)
    live: bool = False  # only meaningful while the charger is reporting


def _live(key):
    return lambda hub, i, d: (hub.live(i) or {}).get(key)


def _in(group, key):
    return lambda hub, i, d: (d.get(group) or {}).get(key)


def _when(group, key):
    return lambda hub, i, d: dt_util.parse_datetime((d.get(group) or {}).get(key) or "")


def _cell(n):
    return lambda hub, i, d: d["finished"]["cell_volts"][n] if d.get("finished") else None


def _power(hub, i, d):
    s = hub.live(i)
    return round(s["volts"] * s["amps"]) if s and "volts" in s else None


def _battery(hub, i, d):
    return hub.battery_name(d["battery"]) if d["battery"] else None


def _on_charger(key):
    return lambda hub, i, d: (hub.live_battery(i) or {}).get(key)


def _minutes_left(hub, i, d):
    t = hub.complete_at(i)
    return max(0, round((t - dt_util.utcnow()).total_seconds() / 60)) if t else None


def _health(hub, i, d):
    return round(100 * d["full_ah"] / d["rated_ah"]) if d.get("full_ah") and d.get("rated_ah") else None


def _cycles(hub, i, d):
    return round(d["delivered_ah"] / d["rated_ah"], 2) if d.get("rated_ah") else None


def _sensor(key, value, cls=None, unit=None, state=S.MEASUREMENT, **kw):
    return Desc(key=key, value=value, device_class=cls, native_unit_of_measurement=unit, state_class=state, **kw)


V, A, F, SEC = UnitOfElectricPotential.VOLT, UnitOfElectricCurrent.AMPERE, UnitOfTemperature.FAHRENHEIT, UnitOfTime.SECONDS
OFF = {"entity_registry_enabled_default": False, "entity_category": DIAG}

CHARGER = (
    _sensor("state", _live("state"), D.ENUM, state=None, live=True,
            options=["no_battery", "standby", "charging", "charged", "battery_cooling", "error"]),
    _sensor("percent", _live("percent"), D.BATTERY, PERCENTAGE, live=True),
    _sensor("voltage", _live("volts"), D.VOLTAGE, V, live=True, suggested_display_precision=1),
    _sensor("current", _live("amps"), D.CURRENT, A, live=True),
    _sensor("power", _power, D.POWER, UnitOfPower.WATT, live=True),
    _sensor("charge_held", _live("charge_ah"), unit=AH, live=True),
    _sensor("complete_at", lambda h, i, d: h.complete_at(i), D.TIMESTAMP, state=None, live=True),
    _sensor("time_left", _minutes_left, D.DURATION, UnitOfTime.MINUTES, live=True),
    _sensor("temperature", _live("temp_f"), D.TEMPERATURE, F, live=True, suggested_display_precision=0),
    _sensor("cell_voltage", _live("cell_max_volts"), D.VOLTAGE, V, live=True, entity_category=DIAG, suggested_display_precision=2),
    _sensor("battery", _battery, state=None, live=True),
    _sensor("last_report", lambda h, i, d: dt_util.parse_datetime(d.get("last_report") or ""), D.TIMESTAMP,
            state=None, entity_category=DIAG),
    _sensor("last_charge_finished", _when("finished", "received"), D.TIMESTAMP, state=None),
    _sensor("last_charge_length", _in("finished", "seconds"), D.DURATION, SEC,
            suggested_unit_of_measurement=UnitOfTime.MINUTES, suggested_display_precision=0),
    _sensor("last_charge_added", _in("finished", "added_ah"), unit=AH),
    _sensor("last_charge_current", _in("finished", "average_amps"), D.CURRENT, A),
    _sensor("last_charge_temperature", _in("finished", "temp_f"), D.TEMPERATURE, F, entity_category=DIAG, suggested_display_precision=0),
    _sensor("last_charge_cell_start", _cell(0), D.VOLTAGE, V, entity_category=DIAG, suggested_display_precision=2),
    _sensor("last_charge_cell_end", _cell(1), D.VOLTAGE, V, entity_category=DIAG, suggested_display_precision=2),
    _sensor("delivered", lambda h, i, d: d["delivered_ah"], unit=AH, state=S.TOTAL_INCREASING),
    _sensor("charges_seen", lambda h, i, d: d["charges_seen"], state=S.TOTAL_INCREASING),
    _sensor("first_used", _when("totals", "first_used"), D.TIMESTAMP, state=None, entity_category=DIAG),
    # The charger's own totals can jump back, so they have no statistics.
    _sensor("own_charging_time", _in("totals", "charging_seconds"), D.DURATION, SEC, None, **OFF),
    _sensor("own_added", _in("totals", "added_ah_total"), None, AH, None, **OFF),
    _sensor("own_started", _in("totals", "charges_started"), state=None, **OFF),
    _sensor("own_finished", _in("totals", "charges_finished"), state=None, **OFF),
    _sensor("raw_percent", _live("percent_raw"), None, PERCENTAGE, None, live=True, **OFF),
    _sensor("raw_4", _in("finished", "raw_4"), state=None, **OFF),
    _sensor("raw_29_31", _in("finished", "raw_29_31"), state=None, **OFF),
)

BATTERY = (
    # Known only while the battery is on a charger; an old value would look current.
    _sensor("battery_percent", _on_charger("percent"), D.BATTERY, PERCENTAGE),
    _sensor("battery_charge_held", _on_charger("charge_ah"), unit=AH),
    # No battery device class: low-battery alerts must not use an old value.
    _sensor("last_percent", lambda h, i, d: d.get("last_percent"), None, PERCENTAGE, icon="mdi:battery-clock"),
    _sensor("health", _health, None, PERCENTAGE),
    _sensor("full_capacity", lambda h, i, d: d.get("full_ah"), unit=AH),
    _sensor("rated_capacity", lambda h, i, d: d.get("rated_ah"), unit=AH, state=None, entity_category=DIAG),
    _sensor("charges", _in("totals", "charges"), state=S.TOTAL_INCREASING),
    _sensor("uses", _in("totals", "uses"), state=S.TOTAL_INCREASING),
    _sensor("charging_time", _in("totals", "charging_seconds"), D.DURATION, SEC, S.TOTAL_INCREASING,
            suggested_unit_of_measurement=UnitOfTime.HOURS, suggested_display_precision=1),
    _sensor("battery_first_used", _when("totals", "first_used"), D.TIMESTAMP, state=None, entity_category=DIAG),
    _sensor("last_used", _when("totals", "last_used"), D.TIMESTAMP, state=None),
    _sensor("battery_delivered", lambda h, i, d: d["delivered_ah"], unit=AH, state=S.TOTAL_INCREASING),
    _sensor("cycles", _cycles, state=S.TOTAL_INCREASING, suggested_display_precision=2),
)


async def async_setup_entry(hass, entry, async_add_entities):
    add_when_seen(hass, entry, async_add_entities, lambda kind, ident: [
        EgoSensor(entry.runtime_data, kind, ident, d) for d in (CHARGER if kind == "charger" else BATTERY)])


class EgoSensor(EgoEntity, SensorEntity):
    entity_description: Desc

    def __init__(self, hub, kind, ident, desc):
        super().__init__(hub, kind, ident, desc.key)
        self.entity_description = desc

    @property
    def available(self):
        return not self.entity_description.live or self.hub.connected(self.ident)

    @property
    def native_value(self):
        return self.entity_description.value(self.hub, self.ident, self.data)
