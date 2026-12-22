"""Lets a real charger try the Mosquitto login files on a copy of the app, away from any real broker.

    1. run.sh ROOTFS PYTHON rehearse.py CONFIG_DIR broker SOCKET MINUTES     the copy, in its private network
    2. rehearse.py outside PORT SOCKET                                       lets chargers in from the network

They meet at SOCKET, a file, so nothing in the private network can reach the real one. Both sides print
what happens. The output has real charger IDs in it: don't share it."""
import asyncio
import os
import pathlib
import sys
import time


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


def join(connect):
    async def handle(reader, writer):
        try:
            up_reader, up_writer = await connect()
        except OSError as e:
            log("not ready:", e)
            writer.close()
            return
        await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))
    return handle


async def outside(port, path):
    inner = join(lambda: asyncio.open_unix_connection(path))

    async def handle(reader, writer):
        peer = writer.get_extra_info("peername")[0]
        log(peer, "connected")
        await inner(reader, writer)
        log(peer, "closed")

    async with await asyncio.start_server(handle, None, port) as server:
        log(f"port {port} leads to the copy")
        await server.serve_forever()


async def follow(name, path, until):
    """Print a log file as it grows."""
    with open(path, errors="replace") as f:
        while time.time() < until:
            if line := f.readline():
                log(name, line.rstrip()[:400])
            else:
                await asyncio.sleep(0.2)


def states(e2e):
    try:
        return {k: v["state"] for k, v in e2e.states().items()}
    except (OSError, SystemExit):  # Home Assistant is restarting
        return {}


async def inside(e2e, processes, conf, root, path, minutes):
    pathlib.Path(path).unlink(missing_ok=True)
    until = time.time() + minutes * 60
    async with await asyncio.start_unix_server(join(lambda: asyncio.open_connection("127.0.0.1", 8883)), path):
        log("READY, for", minutes, "minutes")

        async def values():
            before = {}
            while time.time() < until:
                now = await asyncio.to_thread(states, e2e)
                for k in now:
                    if now[k] != before.get(k) and now[k] not in ("unknown", "unavailable"):
                        log("VALUE", k, "=", now[k])
                before = now
                await asyncio.sleep(2)

        async def keep_running():
            """A new Home Assistant stops after 5 minutes, to restart with its confirmed web settings."""
            while time.time() < until:
                if processes[0].poll() is not None:
                    log("Home Assistant stopped, code", processes[0].returncode, "- starting it again")
                    processes[0] = await asyncio.to_thread(e2e.start_ha)
                await asyncio.sleep(1)

        await asyncio.gather(values(), keep_running(), follow("HA", conf + "/run.log", until), follow("BROKER", root + "/data/log.txt", until))


def main():
    if sys.argv[1] == "outside":
        asyncio.run(outside(int(sys.argv[2]), sys.argv[3]))
        return
    root, _, conf, _, path, minutes = sys.argv[1:7]
    path = os.path.abspath(path)
    import e2e  # reads the same arguments
    processes = list(e2e.set_up("debug", True))
    try:
        asyncio.run(inside(e2e, processes, conf, root, path, float(minutes)))
    finally:
        e2e.stop(processes)


if __name__ == "__main__":
    main()
