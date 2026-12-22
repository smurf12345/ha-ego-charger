"""Runs a throwaway Home Assistant and sets the integration up through its own API, like a user would.
Usage: e2e.py ROOTFS|- FILES CONFIG_DIR direct|broker     (broker mode: through run.sh)"""
import asyncio, json, os, pathlib, shutil, signal, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

ROOTFS, FILES, CONF, MODE = sys.argv[1:5]
here = pathlib.Path(__file__).parent
sys.path[:0] = [str(here), str(here.parents[1])]
sys.argv = ["x", ROOTFS, FILES]
import test_broker as T  # noqa: E402
from tests import frames as F  # noqa: E402

PORT, CHARGER_PORT = (8123, 8883) if MODE == "broker" else (18123, 18883)
URL = f"http://127.0.0.1:{PORT}"
token = None


def call(path, data=None, form=False):
    body = None if data is None else urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
    q = urllib.request.Request(URL + path, body, {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"})
    if token:
        q.add_header("Authorization", "Bearer " + token)
    try:
        return json.load(urllib.request.urlopen(q, timeout=20))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path}: {e.code} {e.read()[:500]}")


def start_ha():
    p = subprocess.Popen([os.path.dirname(sys.executable) + "/hass", "-c", CONF, "--log-file", CONF + "/run.log"] + (["--skip-pip"] if MODE == "broker" else []),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(300):
        try:
            urllib.request.urlopen(URL + "/manifest.json", timeout=2)
        except urllib.error.HTTPError:
            break
        except OSError:
            time.sleep(0.5)
            continue
        break
    return p


def running():
    """Home Assistant only saves on shutdown once it has fully started."""
    for _ in range(200):
        if call("/api/config")["state"] == "RUNNING":
            return
        time.sleep(0.3)
    raise SystemExit("Home Assistant did not finish starting")


def stop_ha(p):
    p.send_signal(signal.SIGTERM)
    p.wait(60)


def states():
    return {s["entity_id"]: s for s in call("/api/states") if s["entity_id"].split(".")[1].startswith("ego_")}


def until(what, test, t=15):
    end = time.time() + t
    while time.time() < end:
        s = states()
        if test(s):
            return T.check(what, True) or s
        time.sleep(0.3)
    T.check(what, False)
    print("   ", {k: v["state"] for k, v in s.items()})
    return s


def register(cid, out):
    """What the real charger does: register, then log in as a device."""
    c = T.Client(cid, T.reg(cid), "sig" + os.urandom(4).hex(), CHARGER_PORT, T.charger_tls())
    c.sub("$dps/registrations/res/#")
    c.send(0x30, T.lp("$dps/registrations/PUT/iotdps-register/?$rid=1"))
    ok = c.cond_first("/202/", 10)
    op = json.loads(c.got[0][1])["operationId"] if ok else "none"
    c.send(0x30, T.lp(f"$dps/registrations/GET/iotdps-get-operationstatus/?$rid=2&operationId={op}"))
    if c.cond_first("/200/", 10):
        out[cid] = json.loads(c.got[-1][1])["registrationState"]["deviceId"]
    c.close()


def device(cid):
    return T.Client(cid, T.hub(cid), "sig" + os.urandom(4).hex(), CHARGER_PORT, T.charger_tls())


def send(c, cid, *frames):
    for f in frames:
        c.pub(f"devices/{cid}/messages/events/", f)


def set_up(level="warning", debug=False):
    """A new Home Assistant with the integration. Broker mode starts as direct and is then switched."""
    global token
    shutil.rmtree(CONF, ignore_errors=True)
    os.makedirs(CONF + "/custom_components")
    shutil.copytree(here.parents[1] / "custom_components/ego_charger", CONF + "/custom_components/ego_charger")
    open(CONF + "/configuration.yaml", "w").write(
        f"http:\n  server_port: {PORT}\n  server_host: 127.0.0.1\napi:\nconfig:\nonboarding:\nlogger:\n  default: warning\n  logs:\n    custom_components.ego_charger: {level}\n")
    nginx = broker = None
    if MODE == "broker":
        nginx = T.prepare()
        T.cert("rsa")
        broker = T.start(True, debug)
    ha = start_ha()
    try:
        cid = URL + "/"
        code = call("/api/onboarding/users", {"client_id": cid, "name": "t", "username": "t", "password": "t", "language": "en"})["auth_code"]
        token = call("/auth/token", {"client_id": cid, "grant_type": "authorization_code", "code": code}, True)["access_token"]
        running()
        flow = "/api/config/config_entries/flow"
        if broker:
            r = call(flow, {"handler": "mqtt", "show_advanced_options": False})
            if r["type"] == "menu":
                r = call(f"{flow}/{r['flow_id']}", {"next_step_id": "broker"})
            r = call(f"{flow}/{r['flow_id']}", {"broker": "127.0.0.1", "port": 1883, "username": "homeassistant", "password": "p-ha", "other_settings": {"set_client_cert": False, "set_ca_cert": "off"}})
            T.check("the MQTT integration is set up", r["type"] == "create_entry")
        r = call(flow, {"handler": "ego_charger", "show_advanced_options": False})
        r = call(f"{flow}/{r['flow_id']}", {"next_step_id": "direct"})
        r = call(f"{flow}/{r['flow_id']}", {"id_prefix": "584348", "port": 18883})
        T.check("the integration is set up", r["type"] == "create_entry" and r["result"]["state"] == "loaded")
        if broker:
            entry = r["result"]["entry_id"]
            r = call(flow, {"handler": "ego_charger", "entry_id": entry})
            r = call(f"{flow}/{r['flow_id']}", {"next_step_id": "broker"})
            r = call(f"{flow}/{r['flow_id']}", {"id_prefix": "584348"})
            T.check("it is switched to the broker", r.get("reason") == "reconfigure_successful")
        time.sleep(1)
    except BaseException:
        stop([ha, broker, nginx])
        raise
    return ha, broker, nginx


def stop(processes):
    if processes[0]:
        stop_ha(processes[0])
    for p in processes[1:]:
        if p:
            p.terminate()


def main():
    ha, broker, nginx = set_up()
    try:
        import threading
        a, b = F.CHARGER_1, F.CHARGER_2
        out = {}
        ts = [threading.Thread(target=register, args=(c, out)) for c in (a, b)]
        [t.start() for t in ts]; [t.join(30) for t in ts]
        T.check("two chargers register at once, each as itself", out == {a: a, b: b})
        ca, cb = device(a), device(b)
        T.check("both log in", ca.ok and cb.ok)
        send(ca, a, F.status(a)); send(cb, b, F.status(b))
        s = until("two chargers appear, both without a battery",
                  lambda s: sum(v["state"] == "no_battery" for v in s.values()) == 2)
        names = sorted(k for k in s if k.endswith("_state"))
        send(ca, a, F.battery_totals(F.BAT_A) + F.history(F.BAT_A), F.status(a, F.BAT_A, "charging", 61))
        until("battery A charges on the first charger", lambda s: s[names[0]]["state"] == "charging" and
              any(k.endswith("_health") and v["state"] == "74" for k, v in s.items()))
        send(ca, a, F.finished(a, F.BAT_A), F.status(a))
        send(cb, b, F.battery_totals(F.BAT_A), F.status(b, F.BAT_A, "charged", 95))
        until("the battery moves to the second charger", lambda s: s[names[0]]["state"] == "no_battery" and s[names[1]]["state"] == "charged")
        n = len(states())
        stop_ha(ha)
        ha = start_ha()
        running()
        s = until("after a restart, saved values are back", lambda s: any(k.endswith("_health") and v["state"] == "74" for k, v in s.items())
                  and any(k.endswith("_charge_received") and v["state"] == "0.6" for k, v in s.items()))
        T.check("no entities lost or doubled", len(s) == n)
        time.sleep(2)
        if not broker:
            register(b, out)
        cb = device(b)
        send(cb, b, F.status(b, F.BAT_A, "charging", 42))
        until("readings continue", lambda s: any(k.endswith("battery_level") and v["state"] == "42" for k, v in s.items()))
        log = open(CONF + "/run.log").read() if os.path.exists(CONF + "/run.log") else ""
        ours = [l for l in log.splitlines() if "ego_charger" in l and "has not been tested" not in l]
        T.check("nothing about us in the Home Assistant log", not ours)
        print("\n".join(ours[:20]))
        if "-v" in os.environ.get("E2E", ""):
            for k, v in sorted(s.items()):
                print("   ", k, "=", v["state"], v["attributes"].get("unit_of_measurement", ""))
    finally:
        stop([ha, broker, nginx])
    print(f"{sum(T.RESULTS)} of {len(T.RESULTS)} passed")
    sys.exit(not all(T.RESULTS))


if __name__ == "__main__":
    main()
