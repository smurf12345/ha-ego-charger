"""The pass-through carries bytes both ways, ends both sides together, and survives a missing target."""
import asyncio
import pathlib
import socket
import sys

import pytest

SCRIPT = pathlib.Path(__file__).parents[1] / "passthrough/forward.py"
pytestmark = pytest.mark.usefixtures("socket_enabled")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_pass_through():
    async def echo(r, w):
        while data := await r.read(1000):
            w.write(data[::-1])
        w.close()

    listen, target = free_port(), free_port()
    p = await asyncio.create_subprocess_exec(
        sys.executable, str(SCRIPT), str(listen), "127.0.0.1", str(target), stdout=asyncio.subprocess.PIPE)
    try:
        assert b"passing port" in await asyncio.wait_for(p.stdout.readline(), 10)
        r, w = await asyncio.open_connection("127.0.0.1", listen)  # nobody at the target yet
        assert await asyncio.wait_for(r.read(), 5) == b""
        w.close()
        server = await asyncio.start_server(echo, "127.0.0.1", target)
        pairs = [await asyncio.open_connection("127.0.0.1", listen) for _ in range(2)]
        for n, (r, w) in enumerate(pairs):
            w.write(b"abc%d" % n)
            assert await asyncio.wait_for(r.readexactly(4), 5) == b"%dcba" % n
        server.close()
        server.close_clients()
        assert await asyncio.wait_for(pairs[0][0].read(), 5) == b""
        for _, w in pairs:
            w.close()
    finally:
        p.kill()
        await p.wait()
