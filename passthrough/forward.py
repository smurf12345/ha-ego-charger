"""Pass charger connections on, unchanged, to another machine.

    python3 forward.py LISTEN_PORT TARGET_HOST TARGET_PORT

For when Mosquitto keeps port 8883 on Home Assistant: DNS sends the charger to the machine
running this, and the integration listens on another port. See README.md here. Python 3.11 or
newer, nothing to install. The encrypted bytes are not opened or stored.
"""
import asyncio
import sys
import time


HOLD = 60  # seconds to keep a charger waiting while Home Assistant restarts


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


async def pipe(reader, writer):
    total = 0
    try:
        while data := await reader.read(65536):
            total += len(data)
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()  # either side hanging up ends both
    return total


async def main(listen, host, port):
    async def handle(reader, writer):
        peer = writer.get_extra_info("peername")[0]
        # Hanging up at once can make a charger stop trying for a long time.
        until = time.monotonic() + HOLD
        while True:
            try:
                up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(host, port), 10)
                break
            except (OSError, asyncio.TimeoutError) as e:
                if time.monotonic() > until:
                    log(peer, "target unreachable:", type(e).__name__, e)
                    writer.close()
                    return
            await asyncio.sleep(1)
        log(peer, "connected")
        sent, received = await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
        log(peer, f"closed, {sent} bytes from the charger, {received} to it")

    server = await asyncio.start_server(handle, None, listen)
    log(f"passing port {listen} to {host}:{port}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]), sys.argv[2], int(sys.argv[3])))
