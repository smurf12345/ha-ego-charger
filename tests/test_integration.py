"""The integration inside Home Assistant, fed by made-up chargers over real TLS connections."""
import asyncio
from datetime import timedelta
import socket
import ssl
import struct

import pytest
from homeassistant import config_entries
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.ego_charger.azure import HOST
from custom_components.ego_charger.const import DOMAIN
from custom_components.ego_charger.diagnostics import async_get_config_entry_diagnostics
from custom_components.ego_charger.listener import _packet, _read_packet, _text

from .frames import (BAT_A, BAT_B, CHARGER_1, CHARGER_2, NAME_A, NAME_B, battery_totals, finished, history,
                     status, totals)

pytestmark = pytest.mark.usefixtures("socket_enabled")


@pytest.fixture
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def entry(hass, port, tmp_path):
    hass.config.config_dir = str(tmp_path)
    e = MockConfigEntry(domain=DOMAIN, data={"mode": "direct", "port": port}, options={"id_prefix": "584348"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    yield e
    if e.state is config_entries.ConfigEntryState.LOADED:
        await hass.config_entries.async_unload(e.entry_id)


class Charger:
    """Behaves like the real one: registers, logs in again, sends readings."""

    def __init__(self, port, client):
        self.port, self.client = port, client

    async def _login(self, user):
        ctx = ssl._create_unverified_context()
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_ciphers("AES256-SHA256")
        self.r, self.w = await asyncio.open_connection("127.0.0.1", self.port, ssl=ctx, server_hostname=HOST)
        self.w.write(_packet(0x10, _text("MQTT") + b"\x04\xc2\0\0" + _text(self.client) + _text(user) + _text("sig")))
        return (await _read_packet(self.r))[1][1]

    async def connect(self):
        code = await self._login(f"0ne00000ABC/registrations/{self.client}/api-version=2018-09-01-preview")
        if code:
            return code
        self.w.write(_packet(0x82, b"\0\1" + _text("$dps/registrations/res/#") + b"\0"))
        assert (await _read_packet(self.r))[0] == 0x90
        self.w.write(_packet(0x30, _text("$dps/registrations/PUT/iotdps-register/?$rid=1")))
        assert b"/res/202/?$rid=1&retry-after=3" in (await _read_packet(self.r))[1]
        self.w.write(_packet(0x30, _text("$dps/registrations/GET/iotdps-get-operationstatus/?$rid=2&operationId=x")))
        assert self.client.encode() in (await _read_packet(self.r))[1]
        self.w.write(_packet(0xE0))
        self.w.close()
        return await self.hub_login()

    async def hub_login(self):
        return await self._login(f"{HOST}/{self.client}/?api-version=2017-11-08-preview")

    async def send(self, hass, *frames):
        for f in frames:
            self.w.write(_packet(0x32, _text(f"devices/{self.client}/messages/events/") + struct.pack(">H", 7) + f))
            assert await _read_packet(self.r) == (0x40, b"\0\7")
        await hass.async_block_till_done()


def val(hass, platform, ident, key):
    eid = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{ident}_{key}")
    assert eid, f"no {platform} {key} for {ident}"
    s = hass.states.get(eid)
    return s and s.state


async def test_two_chargers_and_a_battery_that_moves(hass, entry, port):
    a, b = Charger(port, CHARGER_1), Charger(port, CHARGER_2)
    assert await asyncio.gather(a.connect(), b.connect()) == [0, 0]
    assert not dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    await a.send(hass, status(CHARGER_1), totals(CHARGER_1))
    await b.send(hass, status(CHARGER_2, BAT_B, "charging", 80, 56.0, 3.0, 5.0))
    assert val(hass, "sensor", CHARGER_1, "state") == "no_battery"
    assert val(hass, "binary_sensor", CHARGER_1, "battery_present") == "off"
    assert val(hass, "sensor", CHARGER_1, "percent") == "unknown"
    assert val(hass, "sensor", CHARGER_2, "state") == "charging"
    assert val(hass, "sensor", CHARGER_2, "power") == "168"
    assert val(hass, "event", CHARGER_2, "activity") == "unknown"  # already there when we first looked

    await a.send(hass, battery_totals(BAT_A) + history(BAT_A))
    assert val(hass, "binary_sensor", CHARGER_1, "battery_present") == "on"
    assert val(hass, "sensor", CHARGER_1, "state") == "unknown"  # until the next report
    ev = hass.states.get(er.async_get(hass).async_get_entity_id("event", DOMAIN, f"{CHARGER_1}_activity"))
    assert [ev.attributes[k] for k in ("event_type", "battery", "battery_id")] == ["battery_inserted", "BA5600T 3456", NAME_A]
    await a.send(hass, status(CHARGER_1, BAT_A, "charging", 60))
    assert val(hass, "sensor", CHARGER_1, "percent") == "60"
    assert val(hass, "sensor", NAME_A, "health") == "74"
    assert [val(hass, "sensor", NAME_A, k) for k in ("charges", "uses")] == ["32", "201"]

    await a.send(hass, finished(CHARGER_1, BAT_A), finished(CHARGER_1, BAT_A))  # sent twice counts once
    assert val(hass, "sensor", CHARGER_1, "last_charge_added") == "0.6"
    assert val(hass, "sensor", CHARGER_1, "charges_seen") == "1"
    assert val(hass, "sensor", NAME_A, "battery_delivered") == "0.6"
    assert val(hass, "sensor", NAME_A, "cycles") == "0.06"

    await a.send(hass, status(CHARGER_1))
    await b.send(hass, battery_totals(BAT_A), status(CHARGER_2, BAT_A, "charged", 95))
    assert val(hass, "sensor", CHARGER_2, "battery") == "10.0 Ah BA5600T 3456"
    assert val(hass, "sensor", CHARGER_1, "battery") == "unknown"
    devices = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert devices == {"EGO charger 0001", "EGO charger 0002", "EGO battery 10.0 Ah BA5600T 3456", "EGO battery 5.0 Ah BA2800T 3457"}

    # restart: saved values come back
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert val(hass, "sensor", NAME_A, "health") == "74"
    assert val(hass, "sensor", CHARGER_1, "charges_seen") == "1"
    assert await a.connect() == 0
    await a.send(hass, status(CHARGER_1, BAT_A))
    assert val(hass, "sensor", NAME_A, "health") == "74"


async def test_battery_level_only_while_on_a_charger(hass, entry, port, freezer):
    keys = ("battery_percent", "battery_charge_held", "last_percent")

    def levels():
        return [val(hass, "sensor", NAME_A, k) for k in keys]

    a, b = Charger(port, CHARGER_1), Charger(port, CHARGER_2)
    await a.connect()
    await b.connect()
    await a.send(hass, battery_totals(BAT_A))
    assert levels() == ["unknown"] * 3  # announced, but not measured yet
    await a.send(hass, status(CHARGER_1, BAT_A, percent=60))
    assert levels() == ["60", "3.0", "60"]
    freezer.tick(5)
    await b.send(hass, battery_totals(BAT_A), status(CHARGER_2, BAT_A, percent=70))  # moved; a has not noticed
    assert levels() == ["70", "3.0", "70"]
    freezer.tick(5)
    await a.send(hass, status(CHARGER_1))
    assert levels() == ["70", "3.0", "70"]
    await b.send(hass, status(CHARGER_2))
    assert levels() == ["unknown", "unknown", "70"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert levels() == ["unknown", "unknown", "70"]
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A, percent=80))
    assert levels()[0] == "80"
    freezer.tick(timedelta(minutes=13))  # the charger goes silent
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert levels() == ["unknown", "unknown", "80"]


async def test_size_joins_the_name_when_reported(hass, entry, port):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, battery_totals(BAT_B))
    reg = dr.async_get(hass)

    def name():
        return next(d.name for d in dr.async_entries_for_config_entry(reg, entry.entry_id) if "battery" in d.name)

    assert (name(), val(hass, "sensor", CHARGER_1, "battery")) == ("EGO battery BA2800T 3457", "BA2800T 3457")
    ids = set(hass.states.async_entity_ids())
    await a.send(hass, status(CHARGER_1, BAT_B, rated=5.0))
    assert (name(), val(hass, "sensor", CHARGER_1, "battery")) == (
        "EGO battery 5.0 Ah BA2800T 3457", "5.0 Ah BA2800T 3457")
    assert set(hass.states.async_entity_ids()) == ids
    eid = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{NAME_B}_health")
    assert hass.states.get(eid).name.startswith("EGO battery 5.0 Ah BA2800T 3457")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert name() == "EGO battery 5.0 Ah BA2800T 3457"


async def test_own_battery_name(hass, entry, port):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A))
    reg = dr.async_get(hass)
    device = next(d for d in dr.async_entries_for_config_entry(reg, entry.entry_id) if "battery" in d.name)
    reg.async_update_device(device.id, name_by_user="Mower")
    await a.send(hass, finished(CHARGER_1, BAT_A), status(CHARGER_1, BAT_A))
    assert val(hass, "sensor", CHARGER_1, "battery") == "Mower"
    ev = hass.states.get(er.async_get(hass).async_get_entity_id("event", DOMAIN, f"{CHARGER_1}_activity"))
    assert (ev.attributes["event_type"], ev.attributes["battery"]) == ("charge_finished", "Mower")


async def test_both_finish_forms_and_a_full_battery(hass, entry, port):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, battery_totals(BAT_A), finished(CHARGER_1, BAT_A, added=0.3, header=False))
    assert val(hass, "sensor", CHARGER_1, "last_charge_added") == "0.3"
    await a.send(hass, finished(CHARGER_1, BAT_A, minute=40))
    assert val(hass, "sensor", CHARGER_1, "last_charge_added") == "0.6"
    before = val(hass, "event", CHARGER_1, "activity")
    await a.send(hass, finished(CHARGER_1, BAT_B, added=0, minute=50, fading=0))  # already full
    assert val(hass, "sensor", CHARGER_1, "last_charge_added") == "0.6"
    assert val(hass, "sensor", CHARGER_1, "charges_seen") == "2"
    assert val(hass, "event", CHARGER_1, "activity") == before
    await a.send(hass, finished(CHARGER_1, BAT_A, added=3.8, minute=55, steady=900, fading=1470))
    assert val(hass, "sensor", CHARGER_1, "last_charge_current") == "5.8"  # over the whole charge


async def test_finish_estimate(hass, entry, port, freezer):
    a = Charger(port, CHARGER_1)
    await a.connect()

    def shown():
        return val(hass, "sensor", CHARGER_1, "complete_at"), val(hass, "sensor", CHARGER_1, "time_left")

    async def charge(final):
        """The real 10 Ah charge: a report every 5 minutes."""
        first = None
        await a.send(hass, battery_totals(BAT_A) + history(BAT_A))
        assert shown() == ("unknown", "unknown")
        for amps, held, cell in ((9.9, 3.9, 3.93), (9.9, 4.7, 4.03), (9.9, 5.4, 4.14), (5.7, 6.1, 4.18), (2.9, 6.5, 4.18),
                                 (1.7, 6.7, 4.18), (1.1, 6.8, 4.18)):
            await a.send(hass, status(CHARGER_1, BAT_A, "charging", 50, 58.0, amps, held=held, cell=cell))
            first = first or shown()
            before = int(shown()[1])
            freezer.tick(timedelta(minutes=2, seconds=30))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done()
            assert before - int(shown()[1]) in (2, 3)  # counts down between reports
            freezer.tick(timedelta(minutes=2, seconds=33))
        await a.send(hass, finished(CHARGER_1, BAT_A, 3.8, final, steady=900, fading=1470))
        assert shown() == ("unknown", "unknown")
        return int(first[1])

    saved = entry.runtime_data.batteries
    assert await charge(31) == pytest.approx(35, abs=2)
    assert "curve" not in saved[NAME_A]  # not until the charger says it is full
    await a.send(hass, status(CHARGER_1, BAT_A, "charged", 95, amps=0, held=6.9, cell=4.18))
    assert len(saved[NAME_A]["curve"]) == 6 and saved[NAME_A]["end_ah"] == 6.9
    await a.send(hass, status(CHARGER_1))
    assert await charge(32) == pytest.approx(35, abs=1)

    old = saved[NAME_A]["curve"]
    await a.send(hass, status(CHARGER_1), status(CHARGER_2))  # taken off before "charged": learn nothing
    await a.send(hass, battery_totals(BAT_A), status(CHARGER_1, BAT_A, "charging", 80, 58.0, 5.0, held=6, cell=4.18))
    assert saved[NAME_A]["curve"] == old
    was = shown()
    assert was[0] != "unknown"
    assert await hass.config_entries.async_reload(entry.entry_id)  # a restart during a charge
    await hass.async_block_till_done()
    assert shown() == was
    assert entry.runtime_data.batteries[NAME_A]["curve"] == old


async def test_finish_packed_with_other_messages(hass, entry, port):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A), totals(CHARGER_1) + finished(CHARGER_1, BAT_A))
    assert val(hass, "sensor", CHARGER_1, "last_charge_added") == "0.6"
    assert val(hass, "sensor", CHARGER_1, "charges_seen") == "1"


async def test_reconnect_is_not_offline_but_silence_is(hass, entry, port, freezer):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A))
    a.w.close()
    await hass.async_block_till_done()
    assert val(hass, "binary_sensor", CHARGER_1, "connected") == "on"
    assert await a.hub_login() == 0  # the 48-minute login does not register again
    await a.send(hass, status(CHARGER_1, BAT_A, percent=70))
    assert val(hass, "sensor", CHARGER_1, "percent") == "70"
    freezer.tick(timedelta(minutes=13))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert val(hass, "binary_sensor", CHARGER_1, "connected") == "off"
    assert val(hass, "sensor", CHARGER_1, "percent") == "unavailable"
    assert val(hass, "sensor", NAME_A, "rated_capacity") == "10.0"


async def test_accepted_ids(hass, entry, port):
    other = "AABBCC05010200000001"

    async def configure(user_input):
        r = await hass.config_entries.options.async_init(entry.entry_id)
        shown = next(iter(r["data_schema"].schema)).description["suggested_value"]
        r = await hass.config_entries.options.async_configure(r["flow_id"], user_input)
        await hass.async_block_till_done()
        return shown, r

    assert await Charger(port, CHARGER_1).connect() == 0
    assert await Charger(port, other).connect() == 5
    shown, r = await configure({"id_prefix": "58 4348?"})
    assert (shown, r["errors"]) == ("584348", {"id_prefix": "bad_id"})
    await configure({"id_prefix": f" {CHARGER_1.lower()} "})  # one whole ID, sloppily typed
    assert [await Charger(port, c).connect() for c in (CHARGER_1, CHARGER_2)] == [0, 5]
    shown, _ = await configure({"id_prefix": "aabbcc"})
    assert shown == CHARGER_1
    assert [await Charger(port, c).connect() for c in (other, CHARGER_1)] == [0, 5]
    await configure({})  # what the frontend sends for a cleared field
    assert entry.options == {"id_prefix": ""}
    assert await Charger(port, CHARGER_1).connect() == 0
    c = Charger(port, other)
    assert await c.connect() == 0
    await c.send(hass, b"something else entirely")
    assert not dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)  # nothing readable: no device
    await c.send(hass, status(CHARGER_1, BAT_B))
    assert val(hass, "sensor", other, "state") == "charging"


async def test_setup_from_before_the_id_field(hass, entry, port):
    hass.config_entries.async_update_entry(entry, options={"only_ego": True})
    await hass.async_block_till_done()
    assert await Charger(port, "AABBCC05010200000001").connect() == 5
    assert await Charger(port, CHARGER_1).connect() == 0


async def test_junk_connections(hass, entry, port):
    for data in (b"GET / HTTP/1.1\r\n\r\n", b"\x10\xff\xff\xff\xff\xff", b"\x10\x02\0\x99", b"\x30\0"):
        ctx = ssl._create_unverified_context()
        r, w = await asyncio.open_connection("127.0.0.1", port, ssl=ctx)
        w.write(data)
        assert await asyncio.wait_for(r.read(), 5) == b""
        w.close()
    r, w = await asyncio.open_connection("127.0.0.1", port)  # no TLS
    w.write(b"hello there, no TLS here\r\n")
    await asyncio.wait_for(r.read(), 5)
    w.close()
    a = Charger(port, CHARGER_1)
    assert await a.connect() == 0


async def test_diagnostics_hide_ids(hass, entry, port):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A), battery_totals(BAT_A), finished(CHARGER_1, BAT_A))
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    shown = entry.runtime_data.chargers[CHARGER_1]["status"]["charger_id"]
    for secret in (CHARGER_1, NAME_A, shown):
        assert secret not in text
    assert "battery-1" in text and "charger-1" in text


async def test_setup_screens(hass, port, tmp_path):
    hass.config.config_dir = str(tmp_path)
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": "user"})
    assert r["menu_options"] == ["direct", "broker"]
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "direct"})
    with socket.create_server(("0.0.0.0", port)):
        r = await flow.async_configure(r["flow_id"], {"port": port, "id_prefix": "584348"})
        assert r["errors"] == {"port": "port_in_use"}
    r = await flow.async_configure(r["flow_id"], {"port": port})
    assert (r["type"], r["data"], r["options"]) == (
        "create_entry", {"mode": "direct", "port": port}, {"id_prefix": ""})
    await hass.async_block_till_done()
    assert (await flow.async_init(DOMAIN, context={"source": "user"}))["reason"] == "single_instance_allowed"
    await hass.config_entries.async_unload(r["result"].entry_id)


async def test_broker_needs_mqtt(hass):
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": "user"})
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "broker"})
    assert r["reason"] == "mqtt_missing"


async def test_reconfigure_keeps_saved_values(hass, entry, port, monkeypatch):
    from custom_components.ego_charger import mqtt_source

    started = []

    class Broker:
        def __init__(self, hass, accept, on_message):
            self.on_message = on_message

        async def start(self):
            started.append(self)

        async def stop(self):
            started.remove(self)

    async def ready(hass):
        return True

    monkeypatch.setattr(mqtt_source, "BrokerSource", Broker)
    monkeypatch.setattr("homeassistant.components.mqtt.async_wait_for_mqtt_client", ready)
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A), finished(CHARGER_1, BAT_A))

    async def switch(mode, user_input):
        r = await entry.start_reconfigure_flow(hass)
        assert r["menu_options"] == ["direct", "broker"]
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": mode})
        if r["type"] == "form":
            r = await hass.config_entries.flow.async_configure(r["flow_id"], user_input)
        await hass.async_block_till_done()
        return r

    assert (await switch("broker", {}))["reason"] == "mqtt_missing"
    MockConfigEntry(domain="mqtt", state=config_entries.ConfigEntryState.LOADED).add_to_hass(hass)
    assert (await switch("broker", {"id_prefix": "584348"}))["reason"] == "reconfigure_successful"
    assert entry.data == {"mode": "broker"} and len(started) == 1
    with socket.create_server(("127.0.0.1", port)):  # the port is free again
        pass
    assert val(hass, "sensor", CHARGER_1, "charges_seen") == "1"
    started[0].on_message(CHARGER_1, status(CHARGER_1, BAT_A, percent=77))
    await hass.async_block_till_done()
    assert val(hass, "sensor", CHARGER_1, "percent") == "77"

    assert (await switch("direct", {"port": port, "id_prefix": "584348"}))["reason"] == "reconfigure_successful"
    assert not started and entry.state is config_entries.ConfigEntryState.LOADED
    # the same port again, which we hold ourselves
    assert (await switch("direct", {"port": port, "id_prefix": CHARGER_1}))["reason"] == "reconfigure_successful"
    assert entry.options == {"id_prefix": CHARGER_1}
    assert await a.connect() == 0
    await a.send(hass, status(CHARGER_1, BAT_A))
    assert val(hass, "sensor", CHARGER_1, "charges_seen") == "1"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_reconfigure_after_a_failed_start(hass, port, tmp_path):
    hass.config.config_dir = str(tmp_path)
    with socket.create_server(("0.0.0.0", 0)) as busy:
        e = MockConfigEntry(domain=DOMAIN, data={"mode": "direct", "port": busy.getsockname()[1]}, options={"id_prefix": ""})
        e.add_to_hass(hass)
        assert not await hass.config_entries.async_setup(e.entry_id)
        assert e.state is config_entries.ConfigEntryState.SETUP_RETRY
        r = await e.start_reconfigure_flow(hass)
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "direct"})
        await hass.config_entries.flow.async_configure(r["flow_id"], {"port": port})
        await hass.async_block_till_done()
    assert e.state is config_entries.ConfigEntryState.LOADED
    assert await Charger(port, CHARGER_1).connect() == 0
    await hass.config_entries.async_unload(e.entry_id)


async def test_saves_while_reports_keep_coming(hass, entry, port, freezer, hass_storage):
    a = Charger(port, CHARGER_1)
    await a.connect()
    key = f"{DOMAIN}.{entry.entry_id}"
    for i in range(9):  # every 5 seconds, as after a new connection
        await a.send(hass, status(CHARGER_1, BAT_A, percent=60 + i))
        freezer.tick(5)
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
    assert CHARGER_1 in hass_storage[key]["data"]["chargers"]
    freezer.tick(31)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass_storage[key]["data"]["chargers"][CHARGER_1]["status"]["percent"] == 68  # the last one too


async def test_cell_voltages_show_two_decimals(hass, entry, port):
    a = Charger(port, CHARGER_1)
    await a.connect()
    await a.send(hass, status(CHARGER_1, BAT_A), finished(CHARGER_1, BAT_A))
    reg = er.async_get(hass)
    for key in ("cell_voltage", "last_charge_cell_start", "last_charge_cell_end"):
        e = reg.async_get(reg.async_get_entity_id("sensor", DOMAIN, f"{CHARGER_1}_{key}"))
        assert e.options["sensor"]["suggested_display_precision"] == 2
