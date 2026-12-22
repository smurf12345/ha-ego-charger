"""Keeps what each charger and battery last said, and saves it."""
from datetime import datetime, timedelta
import logging

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CONF_ID_PREFIX, DEFAULT_ID_PREFIX, DOMAIN, EVENT_FINISHED, EVENT_INSERTED, OFFLINE_AFTER
from .decoder import Tracker
from .estimate import TOP_CELL_VOLTS, learn_curve, seconds_left

_LOGGER = logging.getLogger(__name__)
SAVE_DELAY = 30


class Hub:
    def __init__(self, hass: HomeAssistant, entry):
        self.hass, self.entry = hass, entry
        self.chargers: dict[str, dict] = {}
        self.batteries: dict[str, dict] = {}
        self.source = None
        self._tracker = Tracker()
        self._inserted_at: dict[str, datetime] = {}
        self._online: dict[str, bool] = {}
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._save_waiting = False
        self._unsub: CALLBACK_TYPE | None = None
        self.signal_new = f"{DOMAIN}_{entry.entry_id}_new"

    def signal(self, kind, ident):
        return f"{DOMAIN}_{self.entry.entry_id}_{kind}_{ident}"

    def accept(self, client):
        return client.upper().startswith(self.entry.options.get(CONF_ID_PREFIX, DEFAULT_ID_PREFIX))

    async def load(self):
        if data := await self._store.async_load():
            self.chargers, self.batteries = data["chargers"], data["batteries"]
            self._tracker.full = {k: tuple(v) for k, v in data["full"].items()}
        self._online = {c: self.connected(c) for c in self.chargers}
        self._unsub = async_track_time_interval(self.hass, self._check_online, timedelta(minutes=1))

    async def stop(self):
        if self._unsub:
            self._unsub()
        if self.source:
            await self.source.stop()
        await self._store.async_save(self._data())

    def _save_soon(self):
        """A new request would postpone a waiting save, and a charger can report every 5 seconds."""
        if not self._save_waiting:
            self._save_waiting = True
            self._store.async_delay_save(self._data, SAVE_DELAY)

    def _data(self):
        self._save_waiting = False
        return {"chargers": self.chargers, "batteries": self.batteries, "full": self._tracker.full}

    def connected(self, client):
        last = dt_util.parse_datetime(self.chargers[client].get("last_report") or "")
        return last is not None and dt_util.utcnow() - last < OFFLINE_AFTER

    @callback
    def _check_online(self, _now):
        for c in self.chargers:
            if (now := self.connected(c)) != self._online.get(c) or self.complete_at(c):  # minutes count down
                self._online[c] = now
                async_dispatcher_send(self.hass, self.signal("charger", c))
                if b := self.chargers[c]["battery"]:
                    async_dispatcher_send(self.hass, self.signal("battery", b))

    def live(self, client):
        """The last status, if it is current and about the battery that is on the charger now."""
        c = self.chargers[client]
        s = c.get("status")
        return s if s and self.connected(client) and s["battery_id"] == c.get("battery") else None

    def complete_at(self, client):
        """When the charge should be done, or None."""
        return dt_util.parse_datetime(self.chargers[client].get("complete_at") or "") if self.live(client) else None

    def live_battery(self, battery):
        """The last status about this battery while it is on a charger, or None."""
        on = [c for c, d in self.chargers.items() if d["battery"] == battery and self.live(c)]
        # Two only while a moved battery's old charger has not reported yet: the newest report is right.
        return self.live(max(on, key=lambda c: self.chargers[c]["last_report"])) if on else None

    def battery_label(self, battery):
        """Such as "5.0 Ah BA2800T 1234": size once reported, model, last digits of the ID."""
        b = self.batteries[battery]
        return " ".join(filter(None, (f"{b['rated_ah']:.1f} Ah" if b.get("rated_ah") else None, b["model"], battery[-4:])))

    def battery_name(self, battery):
        """The user's own name for it, or the label."""
        devices = dr.async_entries_for_config_entry(dr.async_get(self.hass), self.entry.entry_id)
        own = next((d.name_by_user for d in devices if (DOMAIN, "battery_" + battery) in d.identifiers), None)
        return own or self.battery_label(battery)

    @callback
    def message(self, client, payload):
        """One raw message from a charger."""
        found = self._tracker.feed(payload)
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("Message %s: %s", [m["type"] for m in found], payload.hex())
        msgs = [m for m in found if m["type"] not in ("invalid", "unknown")]
        if not msgs:
            return
        new = client not in self.chargers
        c = self.chargers.setdefault(client, {"battery": None, "delivered_ah": 0.0, "charges_seen": 0})
        c["last_report"] = dt_util.utcnow().isoformat()
        self._online[client] = True
        fresh, sized = [], []
        touched, events = {c["battery"]} - {None}, []  # the one that was on it may be gone now
        for m in msgs:
            if b := m.get("battery_id"):
                if b not in self.batteries:
                    self.batteries[b] = {"model": m["battery_model"], "delivered_ah": 0.0}
                    fresh.append(b)
                if m["battery_model"]:
                    self.batteries[b]["model"] = m["battery_model"]
                touched.add(b)
            getattr(self, "_on_" + m["type"])(client, c, m, events)
            if m.get("rated_ah") and self.batteries[b].get("rated_ah") != m["rated_ah"]:
                self.batteries[b]["rated_ah"] = m["rated_ah"]
                sized.append(b)
        for b in fresh:
            async_dispatcher_send(self.hass, self.signal_new, "battery", b)
        for b in sized:
            if b not in fresh:  # the size belongs in the name, but comes minutes after the battery itself
                dr.async_get(self.hass).async_get_or_create(
                    config_entry_id=self.entry.entry_id, identifiers={(DOMAIN, "battery_" + b)},
                    name=f"EGO battery {self.battery_label(b)}")
        for b in touched:
            if b in self._tracker.full:
                self.batteries[b]["full_ah"] = self._tracker.full[b][1]
        if new:
            async_dispatcher_send(self.hass, self.signal_new, "charger", client)
        async_dispatcher_send(self.hass, self.signal("charger", client))
        for b in touched:
            async_dispatcher_send(self.hass, self.signal("battery", b))
        for kind, data in events:
            async_dispatcher_send(self.hass, self.signal("event", client), kind, data)
        self._save_soon()

    def _place(self, client, c, battery, events, announced):
        """Note which battery is on the charger. announced: the charger said so itself just now."""
        known = "status" in c or "battery_seen" in c
        changed = battery != c["battery"]
        c["battery"], c["battery_seen"] = battery, True
        if changed or announced:
            c["complete_at"], c["points"], c["learning"] = None, [], None
        if not battery:
            return
        now, last = dt_util.utcnow(), self._inserted_at.get(client)
        again = announced and (last is None or now - last > timedelta(seconds=60))
        if (changed and (known or announced)) or again:
            self._inserted_at[client] = now
            events.append((EVENT_INSERTED, {
                "battery": self.battery_name(battery), "battery_id": battery,
                "model": self.batteries[battery]["model"]}))

    def _on_status(self, client, c, m, events):
        self._place(client, c, m["battery_id"], events, False)
        c["status"] = m
        if m["battery_id"]:
            self.batteries[m["battery_id"]]["last_percent"] = m["percent"]
            self._estimate(c, m, self.batteries[m["battery_id"]])

    def _estimate(self, c, m, b):
        now, points = dt_util.utcnow(), c.setdefault("points", [])
        c["complete_at"] = None
        if m["state"] == "charging":
            left = seconds_left(m, b.get("curve"), b.get("end_ah"))
            if left is not None:
                c["complete_at"] = (now + timedelta(seconds=left + 30)).replace(second=0, microsecond=0).isoformat()
            if m["amps"] > 0 and (not points or now.timestamp() - points[-1][0] >= 60):
                points.append([now.timestamp(), m["amps"], m["cell_max_volts"]])
        elif m["state"] == "charged" and c.get("learning"):  # only a charge that really ended full
            b["curve"], b["end_ah"], c["learning"] = c["learning"], m["charge_ah"], None

    def _learn(self, c, m):
        """A finished charge shows how this battery's current fades."""
        now, points = dt_util.utcnow().timestamp(), c.get("points") or []
        seen = [[amps, now - t] for t, amps, volts in points if volts >= TOP_CELL_VOLTS]
        steady = [amps for t, amps, volts in points if volts < TOP_CELL_VOLTS]
        if m["steady_seconds"] > 60 and steady:
            seen.append([max(steady), m["fading_seconds"]])
        c["learning"], c["points"], c["complete_at"] = learn_curve(seen), [], None

    def _on_battery_totals(self, client, c, m, events):
        if m["battery_id"]:
            self._place(client, c, m["battery_id"], events, True)
            self.batteries[m["battery_id"]]["totals"] = m

    def _on_history(self, client, c, m, events):
        pass  # the tracker already took the full capacity from it

    def _on_totals(self, client, c, m, events):
        c["totals"] = m

    def _on_finished(self, client, c, m, events):
        if not m["added_ah"] and m["seconds"] <= 10:
            return  # a full battery was put on: the charger looked for 5 seconds and added nothing
        last = c.get("finished")
        if last and (last["start"], last["battery_id"]) == (m["start"], m["battery_id"]):
            return  # the same charge, sent again
        if m["battery_id"] == c["battery"]:
            self._learn(c, m)
        c["finished"] = m | {"received": dt_util.utcnow().isoformat()}
        c["delivered_ah"] = round(c["delivered_ah"] + m["added_ah"], 1)
        c["charges_seen"] += 1
        if m["battery_id"]:
            b = self.batteries[m["battery_id"]]
            b["delivered_ah"] = round(b["delivered_ah"] + m["added_ah"], 1)
        events.append((EVENT_FINISHED, {
            "battery": self.battery_name(m["battery_id"]) if m["battery_id"] else None, "battery_id": m["battery_id"],
            "model": m["battery_model"], "added_ah": m["added_ah"], "seconds": m["seconds"]}))
