"""Plays recordings through the listener and compares every message with the reference decoder.
Usage: replay.py REFERENCE_FOLDER LOG...   (recordings hold real IDs: never add them to this repository)"""
import asyncio, importlib.util, pathlib, re, ssl, subprocess, sys, tempfile

here = pathlib.Path(__file__).parents[1] / "custom_components"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


import types
pkg = types.ModuleType("ego"); pkg.__path__ = [str(here / "ego_charger")]; sys.modules["ego"] = pkg
from ego import decoder, listener  # noqa: E402
ref = load("ref_decoder", pathlib.Path(sys.argv[1]) / "decoder.py")


async def main():
    sent, got = [], []
    for f in sys.argv[2:]:
        for l in open(f, errors="replace"):
            if m := re.search(r"MESSAGE devices/(\w+)/\S+ hex: ([0-9a-f]+)", l):
                sent.append((m[1], bytes.fromhex(m[2])))
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", d + "/k", "-out", d + "/c",
                        "-days", "2", "-subj", "/CN=x"], check=True, capture_output=True)
        s = listener.ChargerListener(lambda c: True, lambda c, p: got.append((c, p)), listener.server_context(d + "/c", d + "/k"))
        await s.start(0, "127.0.0.1")
    ctx = ssl._create_unverified_context(); ctx.maximum_version = ssl.TLSVersion.TLSv1_2; ctx.set_ciphers("AES256-SHA256")
    r, w = await asyncio.open_connection("127.0.0.1", s.port, ssl=ctx)
    t, P = listener._text, listener._packet
    w.write(P(0x10, t("MQTT") + b"\4\2\0\0" + t(sent[0][0])))
    await r.readexactly(4)
    for c, p in sent:
        w.write(P(0x30, t(f"devices/{c}/messages/events/") + p)); await w.drain()
    w.write(P(0xC0)); await r.readexactly(2); await s.stop()
    a, b = decoder.Tracker(), ref.Tracker()
    A, B = [a.feed(p) for _, p in got], [b.feed(p) for _, p in sent]
    print(len(sent), "sent,", len(got), "received;", sum(map(len, A)), "readings; bytes equal:", got == sent, "readings equal:", A == B)
    sys.exit(not (got == sent and A == B and sent))


asyncio.run(main())
