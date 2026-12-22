"""Checks mosquitto/ against the real Mosquitto app software. Start with run.sh."""
import http.server, json, os, re, select, shutil, socket, ssl, struct, subprocess, sys, threading, time

ROOT, FILES = sys.argv[1:3]
ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin", "SUPERVISOR_TOKEN": "test"}
ID1, ID2 = "58434805010200000001", "58434805010200000002"
HOST = "global.azure-devices-provisioning.net"
RESULTS = []


def check(name, ok):
    RESULTS.append(ok)
    print("  ok  " if ok else " FAIL ", name, flush=True)


def inside(*cmd, **kw):
    return subprocess.run(["/usr/sbin/chroot", ROOT, *cmd], env=ENV, check=True, capture_output=True, **kw).stdout.decode()


def put(path, text):
    os.makedirs(os.path.dirname(ROOT + path), exist_ok=True)
    with open(ROOT + path, "w") as f:
        f.write(text)


class Supervisor(http.server.BaseHTTPRequestHandler):
    """Stands in for Home Assistant's own user check."""
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        self.send_response(200 if "hauser" in body and "hapass" in body else 401)
        self.end_headers()

    def log_message(self, *a):
        pass


def lp(b):
    b = b.encode() if isinstance(b, str) else b
    return struct.pack(">H", len(b)) + b


class Client:
    def __init__(self, cid, user, pw, port=1883, ctx=None):
        s = socket.create_connection(("127.0.0.1", port), 5)
        self.s = ctx.wrap_socket(s, server_hostname=HOST) if ctx else s
        self.lock = threading.Lock()  # a TLS connection must not be used by two threads at once
        self.got, self.acks, self.closed, self.cond, self.pid = [], {}, False, threading.Condition(), 0
        self.send(0x10, lp("MQTT") + b"\x04\xc2" + struct.pack(">H", 60) + lp(cid) + lp(user) + lp(pw))
        threading.Thread(target=self.loop, daemon=True).start()
        self.code = self.wait(2)[1:] or b"\xff"
        self.ok = self.code == b"\0"

    def send(self, h, b):
        n, l = len(b), b""
        while True:
            n, d = n >> 7, n & 127
            l += bytes([d | (128 if n else 0)])
            if not n:
                break
        try:
            with self.lock:
                self.s.sendall(bytes([h]) + l + b)
        except OSError:
            self.closed = True

    def exact(self, n):
        b = b""
        while len(b) < n:
            while not (getattr(self.s, "pending", int)() or select.select([self.s], [], [], 1)[0]):
                pass
            with self.lock:
                c = self.s.recv(n - len(b))
            if not c:
                raise EOFError
            b += c
        return b

    def loop(self):
        try:
            while True:
                h, n, k = self.exact(1)[0], 0, 0
                while True:
                    x = self.exact(1)[0]
                    n |= (x & 127) << k
                    k += 7
                    if not x & 128:
                        break
                b = self.exact(n)
                with self.cond:
                    if h >> 4 == 3:
                        t = struct.unpack(">H", b[:2])[0]
                        self.got.append((b[2:2 + t].decode(), b[2 + t:]))
                    else:
                        self.acks[h >> 4] = b
                    self.cond.notify_all()
        except (EOFError, OSError, ValueError):  # ValueError: closed by us
            with self.cond:
                self.closed = True
                self.cond.notify_all()

    def wait(self, kind, t=5):
        with self.cond:
            self.cond.wait_for(lambda: kind in self.acks or self.closed, t)
            return self.acks.pop(kind, b"")

    def sub(self, topic):
        self.pid += 1
        self.send(0x82, struct.pack(">H", self.pid) + lp(topic) + b"\0")
        return self.wait(9)[2:] == b"\0"

    def pub(self, topic, body=b"x"):
        self.pid += 1
        self.send(0x32, lp(topic) + struct.pack(">H", self.pid) + body)
        self.wait(4, 2)

    def has(self, topic, t=1.0):
        with self.cond:
            return self.cond.wait_for(lambda: any(topic == x for x, _ in self.got), t)

    def close(self):
        self.s.close()


def reg(cid):
    return f"0ne00000ABC/registrations/{cid}/api-version=2018-09-01-preview&ClientVersion=1.2.14"


def hub(cid):
    return f"{HOST}/{cid}/?api-version=2017-11-08-preview&DeviceClientType=iothubclient/1.2.14 (native; freertos; esp platform)"


def start(custom, debug=False):
    """The same setup the app's own start scripts do."""
    shutil.rmtree(ROOT + "/share/mosquitto", ignore_errors=True)
    if custom:
        shutil.copytree(FILES, ROOT + "/share/mosquitto")
    conf = {"cafile": "/ssl/c.pem", "certfile": "/ssl/c.pem", "keyfile": "/ssl/k.pem", "customize": custom,
            "customize_folder": "mosquitto", "log_dest": [], "log_type": [], "require_certificate": False,
            "ssl": True, "debug": debug}
    put("/etc/mosquitto/mosquitto.conf", inside("tempio", "-template", "/usr/share/tempio/mosquitto.gtpl",
                                                input=json.dumps(conf).encode()))
    log = open(ROOT + "/data/log.txt", "w")
    p = subprocess.Popen(["/usr/sbin/chroot", ROOT, "mosquitto", "-c", "/etc/mosquitto/mosquitto.conf"],
                         env=ENV, stdout=log, stderr=log)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", 8883), 1).close()
            return p
        except OSError:
            time.sleep(0.1)
    print(open(ROOT + "/data/log.txt").read()[-3000:])
    sys.exit("the broker did not start")


def cert(kind):
    alg = ["ec", "-pkeyopt", "ec_paramgen_curve:P-256"] if kind == "ecdsa" else ["rsa:2048"]
    subprocess.run(["openssl", "req", "-x509", "-newkey", *alg, "-nodes", "-keyout", ROOT + "/ssl/k.pem",
                    "-out", ROOT + "/ssl/c.pem", "-days", "30", "-subj", "/CN=" + HOST], check=True, capture_output=True)


def charger_tls():
    """Only what the real charger has been seen using."""
    c = ssl._create_unverified_context()
    c.maximum_version = ssl.TLSVersion.TLSv1_2
    c.set_ciphers("AES256-SHA256")
    return c


def normal_logins(label):
    print(label)
    for user, pw in (("homeassistant", "p-ha"), ("addons", "p-addons"), ("legacy", "p-legacy"), ("hauser", "hapass")):
        c = Client("n-" + user, user, pw)
        check(f"{user} logs in", c.ok)
        check(f"{user} can subscribe to everything", c.sub("#"))
        c.pub("home/" + user)
        check(f"{user} can publish and receive", c.has("home/" + user))
        c.close()
    for user, pw in (("homeassistant", "wrong"), ("legacy", ""), ("hauser", "wrong"), ("nobody", "x"), ("", "")):
        check(f"refused: {user or '(empty)'} / {pw or '(empty)'}", not Client("bad", user, pw).ok)


class Registrar:
    """What the integration will do: answer registrations through the broker."""
    def __init__(self):
        self.c = Client("ha", "homeassistant", "p-ha")
        self.seen, self.waiting = 0, {}
        for t in ("$SYS/broker/log/N", "$dps/registrations/PUT/#", "$dps/registrations/GET/#", "devices/+/messages/events/#"):
            check("Home Assistant can subscribe to " + t, self.c.sub(t))
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            with self.c.cond:
                self.c.cond.wait_for(lambda: len(self.c.got) > self.seen)
                new, self.seen = self.c.got[self.seen:], len(self.c.got)
            for t, body in new:
                m = re.search(r" as (584348[0-9A-F]{14}) \(.*u'0ne\w+/registrations/", body.decode(errors="replace"))
                if t.startswith("$SYS") and m:
                    self.waiting[m[1]] = time.time()
                rid = re.search(r"\$rid=(\d+)", t)
                if t.startswith("$dps/registrations/PUT/"):
                    for cid in [c for c, at in self.waiting.items() if time.time() - at < 30]:
                        self.reply(f"$dps/registrations/res/202/?$rid={rid[1]}&retry-after=3&id={cid}",
                                   {"operationId": "4.local." + cid, "status": "assigning"})
                elif t.startswith("$dps/registrations/GET/"):
                    cid = re.search(r"operationId=4\.local\.(\w+)", t)[1]
                    self.waiting.pop(cid, None)
                    self.reply(f"$dps/registrations/res/200/?$rid={rid[1]}&id={cid}",
                               {"operationId": "4.local." + cid, "status": "assigned",
                                "registrationState": {"deviceId": cid, "assignedHub": HOST}})

    def reply(self, topic, obj):  # QoS 0, so this thread never waits for itself
        self.c.send(0x30, lp(topic) + json.dumps(obj).encode())


def register(cid, out, gate, ctx):
    gate.wait()
    c = Client(cid, reg(cid), f"SharedAccessSignature sig={os.urandom(8).hex()}&se={int(time.time())}", 8883, ctx)
    if not (c.ok and c.sub("$dps/registrations/res/#")):
        return
    c.send(0x30, lp("$dps/registrations/PUT/iotdps-register/?$rid=1"))
    if not c.cond_first("/202/"):
        return
    op = json.loads(c.got[0][1])["operationId"]
    c.send(0x30, lp(f"$dps/registrations/GET/iotdps-get-operationstatus/?$rid=2&operationId={op}"))
    c.cond_first("/200/")
    out[cid] = c.got[:]
    c.close()


def cond_first(self, part, t=5):
    with self.cond:
        return self.cond.wait_for(lambda: any(part in x for x, _ in self.got), t)


Client.cond_first = cond_first


def charger_tests():
    print("charger logins")
    R = Registrar()
    ctx = charger_tls()
    for round_ in range(5):
        out, gate = {}, threading.Barrier(2)
        ts = [threading.Thread(target=register, args=(c, out, gate, ctx)) for c in (ID1, ID2)]
        [t.start() for t in ts]
        [t.join(15) for t in ts]
        # Its first answer may come twice, because the broker cannot say which charger asked.
        right = all(out.get(c) and all(t.endswith("&id=" + c) and c in b.decode() for t, b in out[c])
                    and json.loads(out[c][-1][1])["registrationState"]["deviceId"] == c for c in (ID1, ID2))
        if not right:
            print("       got", {c[-1]: [(t[23:], b[:60]) for t, b in v] for c, v in out.items()})
        check(f"two chargers register at once, each gets only its own answers ({round_ + 1}/5)", right)
    a = Client(ID1, hub(ID1), "sig-one", 8883, ctx)
    b = Client(ID2, hub(ID2), "sig-two", 8883, ctx)
    check("both log in as devices", a.ok and b.ok)
    check("charger can subscribe to its own channel", a.sub(f"devices/{ID1}/messages/devicebound/#"))
    raw = bytes(range(256))
    a.pub(f"devices/{ID1}/messages/events/", raw)
    check("its readings arrive, byte for byte",
          R.c.has(f"devices/{ID1}/messages/events/") and (f"devices/{ID1}/messages/events/", raw) in
          [(t, p[-256:]) for t, p in R.c.got])
    print("what a charger must not do")
    watch = Client("watch", "legacy", "p-legacy")
    watch.sub("#")
    for t in ("#", "$SYS/#", "home/#", "homeassistant/#", f"devices/{ID2}/messages/devicebound/#", "devices/#", "+/+", "$dps/#"):
        check("subscribe refused: " + t, not a.sub(t) and not a.closed)
    for t in ("home/light/set", "homeassistant/switch/x/config", f"devices/{ID2}/messages/events/",
              f"devices/{ID1}/messages/devicebound/x", "$dps/registrations/res/200/?$rid=2&id=" + ID2):
        a.pub(t)
        check("publish dropped: " + t, not watch.has(t, 0.4) and not b.has(t, 0.1))
    n = len(R.c.got)
    a.pub(f"devices/{ID1}/messages/events/", b"still here")
    time.sleep(0.3)
    check("the charger's connection survived all of that", any(b == b"still here" for _, b in R.c.got[n:]))
    again = Client(ID1, hub(ID1), "sig-changed", 8883, ctx)
    check("a new password for the same charger works (48-minute login)", again.ok)
    print("names that only look like a charger")
    for cid, user in ((ID1, hub(ID2)), ("evil", hub(ID1)), ("evil", reg("evil")), (ID1, "homeassistant"), (ID1, "admin"),
                      (ID1 + "x", hub(ID1 + "x")), (ID1, HOST), (ID1, "x/" + hub(ID1)), (ID1.lower() + "a", hub(ID1))):
        check(f"refused: {cid[-6:]} as {user[:60]}", not Client(cid, user, "x").ok)
    tricky = Client("odd", "legacy", "p-legacy")
    check("normal login still works alongside", tricky.ok)


def prepare():
    put("/etc/hosts", "127.0.0.1 localhost\n127.0.0.2 supervisor\n")
    lines = [u + ":" + inside("pw", "-p", p).strip() for u, p in (("homeassistant", "p-ha"), ("addons", "p-addons"), ("legacy", "p-legacy"))]
    put("/etc/mosquitto/pw", "\n".join(lines) + "\n")
    put("/etc/mosquitto/acl", "user homeassistant\nuser addons\nuser legacy\n")
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.2", 80), Supervisor).serve_forever, daemon=True).start()
    ng = inside("tempio", "-template", "/usr/share/tempio/nginx.gtpl", input=b"{}")
    put("/etc/nginx/nginx.conf", ng.replace("/proc/1/fd/1", "/data/nginx.log"))
    return subprocess.Popen(["/usr/sbin/chroot", ROOT, "nginx"], env=ENV)


def main():
    nginx, p = prepare(), None
    try:
        cert("ecdsa")
        p = start(False)
        normal_logins("the app as it is today")
        check("a charger is refused today", not Client(ID1, hub(ID1), "x").ok)
        p.terminate(); p.wait()
        p = start(True)
        normal_logins("the app with our file")
        try:
            Client(ID1, hub(ID1), "x", 8883, charger_tls())
            ec = True
        except ssl.SSLError:
            ec = False
        print("  note  RSA-only charger connection to an ECDSA certificate:", "works" if ec else "fails, needs an RSA certificate")
        p.terminate(); p.wait()
        cert("rsa")
        p = start(True)
        charger_tests()
    finally:
        if p:
            p.terminate()
        nginx.terminate()
    print(f"{sum(RESULTS)} of {len(RESULTS)} passed")
    sys.exit(not all(RESULTS))


if __name__ == "__main__":
    main()
