"""Builds charger messages with made-up IDs."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "custom_components/ego_charger"))
from decoder import crc8, crc16  # noqa: E402

sys.path.pop(0)

CHARGER_1, CHARGER_2 = "58434805010200000001", "58434805010200000002"  # login IDs
# battery IDs as sent, and as shown
BAT_A, BAT_B = bytes.fromhex("5842410b010200303936"), bytes.fromhex("58424109010200303937")
NAME_A, NAME_B = "XBA110102123456", "XBA090102123457"
CLOCK = bytes([26, 12, 22, 10, 20])


def _w(n):
    return n.to_bytes(2, "big")


def charger_bytes(client):
    b = bytearray(bytes.fromhex(client))
    b[9] = 0x30 + b[9]  # the message has a letter or digit here
    return bytes(b)


def status(client, battery=None, mode="charging", percent=50, volts=55.0, amps=2.0, rated=10.0, held=3.0, cell=4.0):
    f = bytearray(48)
    f[:4] = b"\x55\xaa\x30\x11"
    f[21:26], f[37:47] = CLOCK, charger_bytes(client)
    if battery:
        f[5] = {"charging": 4, "cooling": 8, "charged": 12, "standby": 0, "error": 2}[mode]
        f[10:12], f[12], f[13], f[14] = _w(round(volts * 100)), round(held * 10), percent, 70
        f[15:17], f[17:19], f[26], f[27:37] = _w(round(amps * 10)), _w(round(cell * 100)), round(rated * 10), battery
    f[47] = crc8(f[:47])
    return bytes(f)


def battery_totals(battery, charges=32, uses=201, seconds=71604):
    f = bytearray(186)
    f[:4], f[6:16] = b"\x55\xaa\xba\x37", battery
    f[18:20], f[22:24], f[70:74] = _w(charges), _w(uses), seconds.to_bytes(4, "big")
    f[172:178], f[178:184] = bytes([24, 9, 3, 18, 36, 58]), bytes([26, 12, 22, 12, 31, 12])
    f[184:186] = _w(crc16(f[:184]))
    return bytes(f)


def history(battery, record=5, full=7.4):
    f = bytearray(123)
    f[:4], f[6:16], f[18], f[30] = b"\x55\xaa\x7b\x3a", battery, 1, round(full * 10)
    f[99:101], f[103:109] = _w(record), bytes([26, 12, 1, 2, 3, 4])
    f[121:123] = _w(crc16(f[:121]))
    return bytes(f)


def finished(client, battery, added=0.6, minute=30, header=True, steady=5, fading=1135):
    f = bytearray(49)
    f[4], f[5:7], f[7:9], f[9:11] = 1, _w(398), _w(417), _w(steady + fading)
    f[11:15], f[15:17], f[17], f[18] = steady.to_bytes(4, "big"), _w(fading), 66, round(added * 10)
    f[19:29], f[32], f[33:38], f[38:48] = battery, 1 if header else 0xA7, bytes([26, 12, 22, 11, minute]), charger_bytes(client)
    if header:  # the charger has been seen sending both forms
        f[:4] = b"\x55\xaa\x31\x13"
    f[48] = crc8(f[:48])
    return bytes(f)


def totals(client):
    f = bytearray(115)
    f[:4], f[5:9], f[24], f[26], f[78] = b"\x55\xaa\x73\x12", (3170).to_bytes(4, "big"), 45, 5, 1
    f[99:104], f[104:114] = bytes([22, 5, 16, 18, 31]), charger_bytes(client)
    f[114] = crc8(f[:114])
    return bytes(f)
