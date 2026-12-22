"""Decode EGO CH7000 charger messages. Format and confidence: docs/protocol.md. No Home Assistant code here."""
import re
from datetime import datetime, timedelta, timezone

MODELS = {("BA", 9): "BA2800T", ("BA", 11): "BA5600T", ("BA", 15): "BA2242T", ("CH", 5): "CH7000"}
STATUS, TOTALS, BATTERY_TOTALS, HISTORY = 0x11, 0x12, 0x37, 0x3A
SUMMARY = 0x13


def crc8(b):
    """CRC-8/MAXIM (reflected poly 0x8C, init 0)."""
    c = 0
    for x in b:
        c ^= x
        for _ in range(8):
            c = (c >> 1) ^ 0x8C if c & 1 else c >> 1
    return c


def crc16(b):
    """CRC-16/XMODEM (poly 0x1021, init 0)."""
    c = 0
    for x in b:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def _w(b, i):
    return b[i] << 8 | b[i + 1]


def _time(b):
    """Year, month, day, hour, minute[, second] in UTC -> ISO text, or None."""
    try:
        return datetime(2000 + b[0], *b[1:], tzinfo=timezone.utc).isoformat()
    except ValueError:
        return None


def ident(b):
    """10-byte internal ID -> (text, model); not the serial printed on the label."""
    if not any(b):
        return None, None
    if re.fullmatch(rb"[A-Z]{3}", b[:3]) and max(b[3:6]) < 100 and chr(b[9]).isalnum():
        n = int.from_bytes(b[6:9], "big")
        text = f"{b[:3].decode()}{b[3]:02}{b[4]:02}{b[5]:02}{n:05}{chr(b[9])}"
        return text, MODELS.get((text[1:3], b[3]))
    return b.hex(), None  # some batteries send no normal ID


def status(f):
    pct, mode = f[13], (f[5] >> 2) & 3  # bit 2 = charging, bit 3 = cooling, both = charged
    battery, model = ident(f[27:37])
    if f[5] & 0x42 or f[9] & 4:
        state = "error"
    elif f[8] & 4 or mode == 2:
        state = "battery_cooling"
    elif mode == 1:
        state = "charging"
    elif mode == 3:
        state = "charged"
    elif battery is None and pct == 0:
        state = "no_battery"
    else:
        state = "charged" if pct == 100 else "standby"
    d = {"type": "status", "state": state, "time": _time(f[21:26]), "charger_id": ident(f[37:47])[0],
         "battery_present": battery is not None, "battery_id": battery, "battery_model": model}
    if battery is None:
        return d
    return d | {"percent": 100 if state == "charged" else pct, "percent_raw": pct,
                "volts": _w(f, 10) / 100, "amps": _w(f, 15) / 10, "charge_ah": f[12] / 10,
                "rated_ah": f[26] / 10, "temp_f": f[14], "cell_max_volts": _w(f, 17) / 100}


def history(f):
    battery, model = ident(f[6:16])
    return {"type": "history", "battery_id": battery, "battery_model": model,
            "record": _w(f, 99), "kind": {1: "charge", 2: "use"}.get(f[18]), "start": _time(f[103:109]),
            "seconds": int.from_bytes(f[89:93], "big"), "temp_f": [f[21], f[22]],
            "volts": [_w(f, 25) / 100, _w(f, 27) / 100], "full_ah": f[30] / 10,
            "cells_start": [_w(f, 31 + 2 * i) / 100 for i in range(14)],
            "cells_end": [_w(f, 59 + 2 * i) / 100 for i in range(14)]}


def summary(f):
    """Sent once when a charge finishes. 49 bytes, with a normal header or with four zeros instead."""
    battery, model = ident(f[19:29])
    start, secs, charging, added = _time(f[33:38]), _w(f, 9), _w(f, 15), f[18] / 10
    end = start and (datetime.fromisoformat(start) + timedelta(seconds=secs)).isoformat()
    return {"type": "finished", "battery_id": battery, "battery_model": model,
            "charger_id": ident(f[38:48])[0], "start": start, "end_estimate": end, "seconds": secs,
            "not_charging_seconds": int.from_bytes(f[11:15], "big"), "charging_seconds": charging,
            "cell_volts": [_w(f, 5) / 100, _w(f, 7) / 100], "temp_f": f[17], "added_ah": added,
            "average_amps": round(added * 3600 / charging, 1) if charging else None,
            "raw_4": f[4], "raw_29_31": f[29:32].hex()}  # meaning unknown


def totals(f):
    """Charger counters. Only charging_seconds is certain; see docs/protocol.md."""
    return {"type": "totals", "charging_seconds": int.from_bytes(f[5:9], "big"),
            "added_ah_total": f[24] / 10, "charges_started": f[26], "charges_finished": f[78],
            "first_used": _time(f[99:104])}


def _is_summary(f):
    return len(f) == 49 and f[:4] == bytes(4) and f[32] == 0xA7 and crc8(f[:-1]) == f[-1]


def decode(p):
    """One MQTT payload (raw bytes or hex text) -> list of decoded messages."""
    try:
        t = p.decode("ascii").strip().strip('"')
        if re.fullmatch(r"(?:[0-9A-Fa-f]{2}){20,}", t):
            p = bytes.fromhex(t)
    except UnicodeDecodeError:
        pass
    out, i, skipped = [], 0, 0
    while i < len(p):  # one payload can hold several messages, of either kind
        if _is_summary(p[i:i + 49]):
            out.append(summary(p[i:i + 49]))
            i += 49
            continue
        if p[i:i + 2] != b"\x55\xaa" or i + 4 > len(p):
            i, skipped = i + 1, skipped + 1
            continue
        n, kind = p[i + 2], p[i + 3]  # length, type
        f = p[i:i + n]
        if n < 6 or len(f) != n:
            out.append({"type": "invalid", "reason": "cut short", "kind": kind})
            break
        i += n
        ok = crc8(f[:-1]) == f[-1] if kind in (STATUS, TOTALS, SUMMARY) else crc16(f[:-2]) == _w(f, n - 2)
        if not ok:
            out.append({"type": "invalid", "reason": "checksum", "kind": kind})
        elif kind == STATUS and n == 48:
            out.append(status(f))
        elif kind == HISTORY and n == 123:
            out.append(history(f))
        elif kind == SUMMARY and n == 49:
            out.append(summary(f))
        elif kind == TOTALS and n == 115:
            out.append(totals(f))
        elif kind == BATTERY_TOTALS and n == 186:
            battery, model = ident(f[6:16])
            m = {"type": "battery_totals", "battery_id": battery, "battery_model": model,
                 "first_used": _time(f[172:178]), "last_used": _time(f[178:184])}
            if not f[18] & 0x80:  # some batteries set extra bits here; layout unknown, so skip
                m |= {"charges": int.from_bytes(f[18:20], "big"),
                      "uses": int.from_bytes(f[22:24], "big"),
                      "charging_seconds": int.from_bytes(f[70:74], "big")}
            out.append(m)
        else:
            out.append({"type": "unknown", "kind": kind, "length": n})
    if skipped:
        out.append({"type": "unknown", "kind": None, "length": skipped})
    return out


class Tracker:
    """Adds battery health to status messages, using the newest history record seen."""
    def __init__(self):
        self.full = {}  # battery id -> (record, full Ah)

    def feed(self, p):
        msgs = decode(p)
        for m in msgs:
            b = m.get("battery_id")
            if m["type"] == "history" and m["start"] and m["record"] >= self.full.get(b, (-1, 0))[0]:
                self.full[b] = (m["record"], m["full_ah"])
            elif m["type"] == "status" and b in self.full and m["rated_ah"]:
                m["full_ah"] = self.full[b][1]
                m["health_percent"] = round(100 * m["full_ah"] / m["rated_ah"])
        return msgs
