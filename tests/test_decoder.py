"""Real CH7000 messages with IDs and some dates replaced and checksums redone."""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "custom_components/ego_charger"))
from decoder import Tracker, crc8, crc16, decode

EMPTY = bytes.fromhex(
    "55aa301100000000000000000000000000000000001a0c160b15000000000000000000000058434805010200d4"
    "31371d")
HISTORY = bytes.fromhex(
    "55aa7b3a00005842410b010200303936a00101a1025458a21f126716ad004a0153015401550154015501540154"
    "015301530153015301550155015501a301a401a301a301a301a301a201a101a101a101a101a501a501a5a40200"
    "0024c200000000008082bea6011a0102030405aa01000000000000000000005566")
CHARGED = bytes.fromhex(
    "55aa3011008c000000001688465f440000019e00001a0c160b16645842410b01020030393658434805010200d4"
    "31377d")
CHARGING = bytes.fromhex(
    "55aa3011009400000000158f194c420000018e00001a0c160b19285842410b01020030393658434805010200d4"
    "3137fa")
FINISHED = bytes.fromhex(
    "0000000001019801a202f80000000502f343035842410b010200303936000000a71a0c160c1458434805010200"
    "d43137af")


class Decode(unittest.TestCase):
    def test_published_check_values(self):
        self.assertEqual(crc8(b"123456789"), 0xA1)
        self.assertEqual(crc16(b"123456789"), 0x31C3)

    def test_no_battery(self):
        d, = decode(EMPTY)
        self.assertEqual((d["state"], d["battery_id"], "percent" in d), ("no_battery", None, False))
        self.assertFalse(d["battery_present"])
        self.assertTrue(decode(CHARGED)[0]["battery_present"])

    def test_charged(self):
        d, = decode(CHARGED)
        self.assertEqual((d["state"], d["percent"], d["percent_raw"], d["volts"], d["amps"], d["charge_ah"],
                          d["rated_ah"], d["temp_f"], d["battery_model"], d["battery_id"]),
                         ("charged", 100, 95, 57.68, 0, 7.0, 10.0, 68, "BA5600T", "XBA110102123456"))

    def test_charging(self):
        d, = decode(CHARGING)
        self.assertEqual((d["state"], d["percent"], d["volts"], d["rated_ah"]), ("charging", 76, 55.19, 4.0))

    def test_history_gives_health(self):
        t = Tracker()
        h, = t.feed(HISTORY)
        self.assertEqual((h["kind"], h["full_ah"], len(h["cells_end"])), ("charge", 7.4, 14))
        self.assertAlmostEqual(sum(h["cells_end"]), h["volts"][1], delta=h["volts"][1] * 0.02)
        self.assertEqual(t.feed(CHARGED)[0]["health_percent"], 74)

    def test_finished(self):
        d, = decode(FINISHED)
        self.assertEqual((d["type"], d["seconds"], d["added_ah"]), ("finished", 760, 0.3))
        self.assertEqual(d["not_charging_seconds"] + d["charging_seconds"], d["seconds"])
        self.assertEqual((d["cell_volts"], d["temp_f"], d["average_amps"]), ([4.08, 4.18], 67, 1.4))

    def test_finished_with_header(self):
        p = b"\x55\xaa\x31\x13" + FINISHED[4:32] + b"\x01" + FINISHED[33:48]
        self.assertEqual(decode(p + bytes([crc8(p)])), decode(FINISHED))
        self.assertEqual(decode(p + bytes([crc8(p) ^ 1]))[0]["reason"], "checksum")

    def test_joined_hex_and_junk(self):
        self.assertEqual([m["type"] for m in decode(HISTORY + CHARGED)], ["history", "status"])
        self.assertEqual(decode(CHARGED.hex().encode()), decode(CHARGED))
        self.assertEqual(decode(b"{}"), [{"type": "unknown", "kind": None, "length": 2}])
        for p in (CHARGED + FINISHED + CHARGED, FINISHED + CHARGED, CHARGED + FINISHED, CHARGED + b"\0\1" + FINISHED):
            kinds = [m["type"] for m in decode(p)]
            self.assertEqual(kinds.count("finished"), 1)
            self.assertEqual(kinds.count("status"), p.count(CHARGED))
        self.assertEqual([m["type"] for m in decode(FINISHED[:-1] + b"\x01")], ["unknown"])
        self.assertEqual(decode(CHARGED[:-1] + b"\x00")[0]["reason"], "checksum")
        self.assertEqual(decode(CHARGED[:20])[0]["reason"], "cut short")


if __name__ == "__main__":
    unittest.main()
