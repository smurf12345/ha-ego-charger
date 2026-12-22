"""Download diagnostics, with charger and battery IDs replaced."""
from .const import CONF_MODE


async def async_get_config_entry_diagnostics(hass, entry):
    hub = entry.runtime_data
    names = {}
    for n, (c, d) in enumerate(hub.chargers.items(), 1):
        names[c] = f"charger-{n}"
        for group in ("status", "finished"):
            if text := (d.get(group) or {}).get("charger_id"):
                names[text] = f"charger-{n}"
    names |= {b: f"battery-{n}" for n, b in enumerate(hub.batteries, 1)}

    def hide(x):
        if isinstance(x, dict):
            return {hide(k): hide(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [hide(v) for v in x]
        return names.get(x, x) if isinstance(x, str) else x

    return {"mode": entry.data[CONF_MODE], "options": dict(entry.options),
            "chargers": hide(hub.chargers), "batteries": hide(hub.batteries)}
