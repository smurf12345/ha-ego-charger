"""Chargers that log in to the user's own Mosquitto broker (see mosquitto/ in the repository)."""
import logging
import re
import time

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant, callback

from .azure import GET, PUT, registration_reply

_LOGGER = logging.getLogger(__name__)
LOGIN = re.compile(r" as (\S+) \(.*u'0ne\w+/registrations/")


class BrokerSource:
    """A registration message does not say who sent it, so every charger that has just logged in gets
    its own answer, and the broker's topic rules let each one read only the answer tagged with its ID."""

    def __init__(self, hass: HomeAssistant, accept, on_message):
        self._hass, self._accept, self._on_message = hass, accept, on_message
        self._waiting = {}  # client id -> time of login
        self._unsub = []

    async def start(self):
        for topic, handler in (("$SYS/broker/log/N", self._log), (PUT + "#", self._register),
                               (GET + "#", self._status), ("devices/+/messages/events/#", self._reading)):
            self._unsub.append(await mqtt.async_subscribe(self._hass, topic, handler, 0, None))

    async def stop(self):
        while self._unsub:
            self._unsub.pop()()

    @callback
    def _log(self, msg):
        m = LOGIN.search(bytes(msg.payload).decode("utf-8", "replace"))
        if m and self._accept(m[1]):
            self._waiting[m[1]] = time.monotonic()

    async def _answer(self, topic, client):
        reply = registration_reply(topic, client, f"&id={client}")
        await mqtt.async_publish(self._hass, reply[0], reply[1], 0, False)

    async def _register(self, msg):
        now = time.monotonic()
        self._waiting = {c: t for c, t in self._waiting.items() if now - t < 30}
        if not self._waiting:
            _LOGGER.warning("A charger is registering, but its login was not seen. Is 'log_dest topic' set in the broker?")
        for client in list(self._waiting):
            await self._answer(msg.topic, client)

    async def _status(self, msg):
        m = re.search(r"operationId=4\.local\.(\w+)", msg.topic)
        if m and self._accept(m[1]):
            self._waiting.pop(m[1], None)
            await self._answer(msg.topic, m[1])

    @callback
    def _reading(self, msg):
        client = msg.topic.split("/")[1]
        if self._accept(client):
            self._on_message(client, bytes(msg.payload))
