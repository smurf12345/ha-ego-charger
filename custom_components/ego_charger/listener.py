"""Listens for chargers directly: MQTT over TLS, playing the part of Azure. No Home Assistant code here."""
import asyncio
import logging
import ssl
import struct

from .azure import registration_reply

_LOGGER = logging.getLogger(__name__)
MAX_PACKET = 262144
MAX_CONNECTIONS = 32


def server_context(cert, key):
    """TLS settings an old embedded device can use."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    ctx.load_cert_chain(cert, key)
    return ctx


def _text(b):
    b = b.encode()
    return struct.pack(">H", len(b)) + b


def _field(b, i):
    n = struct.unpack_from(">H", b, i)[0]
    if i + 2 + n > len(b):
        raise ValueError("field runs past the packet")
    return b[i + 2:i + 2 + n], i + 2 + n


def _packet(header, body=b""):
    n, size = len(body), b""
    while True:
        n, d = n >> 7, n & 127
        size += bytes([d | (128 if n else 0)])
        if not n:
            return bytes([header]) + size + body


async def _read_packet(reader, first=False):
    header, n, shift = (await reader.readexactly(1))[0], 0, 0
    if first and header != 0x10:
        raise ValueError("no MQTT login")
    while True:
        x = (await reader.readexactly(1))[0]
        n |= (x & 127) << shift
        shift += 7
        if not x & 128:
            break
        if shift > 21:
            raise ValueError("bad MQTT length")
    if n > MAX_PACKET:
        raise ValueError("MQTT packet too large")
    return header, await reader.readexactly(n)


class ChargerListener:
    """accept(client_id) -> bool decides who may log in; on_message(client_id, payload) gets the readings."""

    def __init__(self, accept, on_message, context=None):
        self._accept, self._on_message, self._context = accept, on_message, context
        self._server = None
        self._open = {}  # writer -> client id

    async def start(self, port, host=None):
        self._server = await asyncio.start_server(self._serve, host, port)

    @property
    def port(self):
        return self._server.sockets[0].getsockname()[1]

    async def stop(self):
        if self._server:
            self._server.close()
            for w in list(self._open):
                w.close()
            await self._server.wait_closed()
            self._server = None

    async def _serve(self, reader, writer):
        peer = writer.get_extra_info("peername")
        if len(self._open) >= MAX_CONNECTIONS:
            writer.close()
            return
        self._open[writer] = None
        try:
            if self._context:  # here and not in start_server, which logs an error for every stray connection
                await writer.start_tls(self._context, ssl_handshake_timeout=20)
            await self._talk(reader, writer, peer)
        except (asyncio.IncompleteReadError, OSError, ValueError, IndexError, struct.error, TimeoutError) as e:
            _LOGGER.debug("%s ended: %s %s", peer, type(e).__name__, e)
        finally:
            self._open.pop(writer, None)
            writer.close()

    async def _talk(self, reader, writer, peer):
        _, b = await asyncio.wait_for(_read_packet(reader, True), 20)
        _, i = _field(b, 0)
        flags, keepalive = b[i + 1], struct.unpack_from(">H", b, i + 2)[0]
        raw, i = _field(b, i + 4)
        client = raw.decode("ascii", "replace")
        if not client or not self._accept(client):
            _LOGGER.warning("Refused a login from %s: %r is not an accepted charger ID", peer and peer[0], client[:40])
            writer.write(_packet(0x20, b"\0\5"))
            await writer.drain()
            return
        for w, other in list(self._open.items()):
            if other == client:
                w.close()  # the charger came back before its old connection timed out
        self._open[writer] = client
        writer.write(_packet(0x20, b"\0\0"))
        idle = keepalive * 1.5 + 10 if keepalive else 900
        while True:
            header, b = await asyncio.wait_for(_read_packet(reader), idle)
            kind = header >> 4
            if kind == 3:
                self._publish(writer, client, header, b)
            elif kind == 8:
                i, codes = 2, b""
                while i < len(b):
                    _, i = _field(b, i)
                    codes += bytes([min(b[i], 1)])
                    i += 1
                writer.write(_packet(0x90, b[:2] + codes))
            elif kind == 10:
                writer.write(_packet(0xB0, b[:2]))
            elif kind == 12:
                writer.write(_packet(0xD0))
            elif kind == 14:
                return
            await writer.drain()

    def _publish(self, writer, client, header, b):
        raw, i = _field(b, 0)
        topic = raw.decode("utf-8", "replace")
        if (header >> 1) & 3:
            writer.write(_packet(0x40, b[i:i + 2]))
            i += 2
        if topic.startswith(f"devices/{client}/messages/events/"):
            try:
                self._on_message(client, b[i:])
            except Exception:  # a reading we can't handle must not cut the connection
                _LOGGER.exception("Could not handle a message")
        elif reply := registration_reply(topic, client):
            writer.write(_packet(0x30, _text(reply[0]) + reply[1].encode()))
