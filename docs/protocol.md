# CH7000 protocol notes

Marked **seen** (on a real charger), **app** (from the behaviour of EGO's discontinued app) or **guess**.

## Hardware (from the label)
The charger's label carries FCC ID `2AC7Z-ESPWROOM02` and IC `21098-ESPWROOM02`: Espressif's **ESP-WROOM-02** Wi-Fi module, built on the **ESP8266EX**. It has 2.4 GHz Wi-Fi and no Bluetooth. ESPHome supports this chip family, but the module's link to the charger's main board is unknown and nobody has opened a unit for this project.

## Wi-Fi setup (app; hotspot and port seen)
Press the Wi-Fi button. The charger opens the network `EGO Power+ 700W Charger` at 192.168.4.1, TCP 8080. Send `+SSID=<name>\r\n+PSWD=<password>\r\n`; the reply contains `OK`. 2.4 GHz only.

## Connection (seen)
- DNS: `pool.ntp.org`, then `global.azure-devices-provisioning.net`.
- TLS 1.2 on 8883. It accepts a self-signed certificate.
- Registers through Azure DPS over MQTT, then connects to the "assigned hub" it is given. Client: Azure C SDK 1.2.14 ("freertos; esp platform").
- Publishes raw bytes to `devices/<id>/messages/events/`. Subscribes to `devices/<id>/messages/devicebound/#`.

## Frame (seen)
`55 aa <length> <type> ... <checksum>`. The length covers the whole frame. One MQTT message can hold several frames.
| Type | Length | Content | Checksum |
|---|---|---|---|
| 0x11 | 48 | Status | CRC-8/MAXIM, 1 byte |
| 0x12 | 115 | Charger totals | CRC-8/MAXIM, 1 byte |
| 0x37 | 186 | Battery totals | CRC-16/XMODEM, 2 bytes |
| 0x3a | 123 | Battery history record | CRC-16/XMODEM, 2 bytes |
| 0x13, or none | 49 | Charge summary; sometimes four zeros instead of the header | CRC-8/MAXIM, 1 byte |

About 9% of captured history records fail their checksum and are ignored; the reason is unknown.

## Status, type 0x11, 48 bytes
| Byte | Meaning | Basis |
|---|---|---|
| 5 | 0x04 charging, 0x08 cooling, both = charged, neither = standby; 0x02 or 0x40 = error. 0x10, 0x20 and 0x80 also vary | app; charging and charged seen |
| 6-7 | Changes while charging (5673 to 5852), then holds | unknown |
| 8 | 0x04 = battery cooling | app |
| 9 | 0x04 = error | app |
| 10-11 | Pack voltage x 100 | seen, inferred |
| 12 | Charge held now, Ah x 10. Over one charge, value / percent stayed at 3.3 to 3.4 Ah | strong inference |
| 13 | Percent | app, seen |
| 14 | Temperature in F (66 to 71, rising during a charge) | inferred |
| 15-16 | Charge current, A x 10 (4.7 falling to 0.3). Current x time matches the rise in byte 12 | strong inference |
| 17-18 | Highest cell voltage x 100 | inferred: matches the end voltage in the charge summary on both charges |
| 21-25 | Year, month, day, hour, minute (UTC) | seen |
| 26 | Rated capacity, Ah x 10 (40, 50 and 100) | confirmed by the owner on three batteries |
| 27-36 | Battery internal ID, packed. **All zeros = no battery on the charger.** One battery sent something that is not a normal ID | seen |
| 37-46 | Charger internal ID, packed | seen |
| 47 | CRC | seen |

### IDs are not label serials
Each product has two numbers (app, confirmed on two batteries):
- **Label serial:** `N`, two-letter type, two-digit model code, two-digit year, two-digit week, five digits, `X`. Example shape: `NBA11 21 51 nnnnn X` = BA5600T, 2021 week 51, which matched the December 2021 date on the label.
- **Internal ID** (EGO calls it PSID): starts with `X` and has the same type and model code, but different digits after that. This is what the charger sends.

EGO's cloud linked the two. The label serial appears nowhere in the captured messages, so it cannot be worked out from them.

Packed ID, 10 bytes: three ASCII letters, three one-byte numbers (2 digits each), a 3-byte number (5 digits), one ASCII character.

Model codes: `BA` 11 = BA5600T (confirmed in both numbers), `BA` 09 = BA2800T (confirmed in both numbers), `BA` 15 = BA2242T (label only), `CH` 05 = CH7000 (from the app).

## Battery history record, type 0x3a, 123 bytes
Uploaded when a battery is inserted, several per message, newest first. Checked on more than 200 records from three batteries. Record 1 of one battery is dated in the week it was made.
| Byte | Meaning | Basis |
|---|---|---|
| 6-15 | Battery internal ID | seen |
| 18 | 1 = charge, 2 = use | app; fits the voltages |
| 21, 22 | Start and end temperature, F | inferred |
| 25-26, 27-28 | Start and end pack voltage x 100 | strong inference |
| 30 | Full capacity measured by the battery, Ah x 10 | strong inference: agrees with status byte 12 / percent, and only steps down after a long charge |
| 31-58, 59-86 | 14 cell voltages x 100, at the start and at the end | strong inference: the 14 values add up to the pack voltage within about 1-2% on nearly all records |
| 89-92 | Length in seconds | inferred |
| 99-100 | Record number, counts up by one. On one battery the top bit is also set | seen |
| 101-102 | `a6 01`, marks the date | seen |
| 103-108 | Start time: year, month, day, hour, minute, second (UTC) | seen |
| 121-122 | CRC-16 | seen |

### Battery health
Full capacity / rated capacity (status byte 26). On one battery the capacity stayed at its rated value for two years, then dropped 20% after one long charge, so it probably updates only after a deep discharge and full charge.

## Battery totals, type 0x37, 186 bytes
Sent once when a battery is inserted, in the same message as the newest history records.
| Byte | Meaning | Basis |
|---|---|---|
| 6-15 | Battery internal ID | seen |
| 18-19 | Lifetime charges, any size | strong inference: rose by one after a single 0.3 Ah top-up |
| 22-23 | Lifetime uses (discharge sessions) | inferred: charges + uses + bytes 20-21 is 3 below the newest record number in all three uploads checked (two batteries); did not change over a charge |
| 70-73 | Lifetime seconds charging | strong inference: rose by 784, the length of that charge in the history |
| 74-77 | Perhaps lifetime seconds in use | guess |
| 172-177 | First use: year, month, day, hour, minute, second (UTC) | confirmed by the owner on three batteries |
| 178-183 | Last use, same layout | inferred |
| 184-185 | CRC-16 | seen |

One battery (10 Ah) has the top bit set in many of these bytes, so its counts are not decoded yet. Bytes 26-27 also rose by one over the charge, and the values at 98-101 and 102-105 rose by 594 and 192 (786 together), so they are probably charging seconds split into ranges. The rest is not decoded.

## Charge summary, 49 bytes
Sent once, within about 5 seconds of a charge finishing. **Best "finished" signal.** Two forms with the same layout and CRC-8, both seen from one charger on one day; why it switches is unknown:
- bytes 0-3 zero and byte 32 `a7` (two charges)
- the normal header `55 aa 31 13` and byte 32 `01` (twice; one more was very likely missed by software that knew only the first form)

**A full battery also gets one,** about 8 seconds after it is put on: 5 seconds long, 0 seconds charging, 0 Ah. That is not a charge.

Every byte is listed.
| Byte | Meaning | 4 Ah pack | 5 Ah pack | Basis |
|---|---|---|---|---|
| 0-3 | Zeros, or the normal header | 0 | 0 | seen |
| 4 | Unknown, always 1 so far | 1 | 1 | unknown |
| 5-6 | Highest cell voltage at the start x 100 | 398 | 408 | inferred |
| 7-8 | Highest cell voltage at the end x 100 | 417 | 418 | inferred: matches the status message |
| 9-10 | Length in seconds | 1140 | 760 | strong inference: matches the clock |
| 11-14 | Seconds of steady current, before it starts to fade | 5 | 5 | strong inference: a 10 Ah pack put on low gave 900, and its current began to fade then (9.9 A at about 880 s, 5.7 A at about 1180 s). With 15-16 it adds up to the length |
| 15-16 | Seconds of fading current, until the end | 1135 | 755 | strong inference, same reason (1470 on that pack) |
| 17 | Temperature in F, probably at the start | 66 | 67 | inferred: matches the first status reading on the 4 Ah pack |
| 18 | Charge added, Ah x 10 | 6 | 3 | strong inference: matches the change in charge held |
| 19-28 | Battery internal ID | | | seen |
| 29-31 | Unknown, always zero so far | 0 | 0 | unknown |
| 32 | `a7` in the form with zeros, `01` in the form with a header; meaning unknown | | | seen |
| 33-37 | Start time, to the minute (UTC) | | | seen |
| 38-47 | Charger internal ID | | | seen |
| 48 | CRC-8 | | | seen |

Calculated by `decoder.py`: `average_amps` (charge added / length; rough, because charge added comes in 0.1 Ah steps) and `end_estimate` (start + length; up to a minute early, because the start has no seconds).

## Charger totals, type 0x12, 115 bytes
Sent on its own 5-minute schedule, and again within about 5 seconds of a charge finishing.
| Byte | Meaning | Basis |
|---|---|---|
| 5-8 | Seconds spent charging | strong inference: rises 300 per 5 minutes and stops when the charge ends |
| 24 | Total charge added, Ah x 10 | inferred: rose by 6 and 3, as in the two summaries |
| 26 | Charges started | guess: rose by one for each battery that needed charging |
| 76, 78 | Charges finished; both rise by one at each finish | guess |
| 99-103 | Charger first use: year, month, day, hour, minute (UTC) | confirmed by the owner |
| 104-113 | Charger internal ID | seen |
| 114 | CRC-8 | seen |

**Do not use these as lifetime counters.** After one reconnect every total jumped back to its value from the start of the session (two finished charges were forgotten). The cause is unconfirmed: the charger may have restarted and reloaded an old saved copy, and the battery may have been handled around then. Byte 4 counts in steps of 5 seconds, wraps at 256, and went back too. The rest is not decoded.

## Is a battery on the charger? (seen)
- **Present:** the status message has a battery ID. **Absent:** the ID and all battery values are zero.
- **Inserted:** the charger starts sending battery totals and history right away, even between its 5-minute reports. This works as an "inserted" signal. The full upload took about a minute for a battery with 236 records. A full battery put back on 35 minutes after its charge was also announced at once, but with only its newest records (5 messages). The status message is not sent early: it came at the next scheduled report, 2 min 44 s later. So use battery totals for "inserted" and which battery, and wait for status for percent and state.
- **Removed:** seen within 5 seconds in fast mode. In slow mode nothing is sent at removal; it shows up in the next 5-minute report (tested twice: the scheduled reports 3 min 16 s and 3 min 47 s after removal said no battery, with nothing sent before them). So a "battery present" sensor can be up to about 5 minutes late at turning off.

## Reporting rate (seen)
Every 5 s for about 5.5 min after connecting, then every 5 min. A new connection restarts the 5 s rate without a power cycle, so closing the connection could be used to get fast updates; after a server restart the charger took about 5 min to come back (seen once; its totals had gone back to earlier values. The cause is unconfirmed: it may have restarted itself after losing the connection, or the battery may have been handled around then). It has also reconnected once without any restart and kept its totals. It does not send the battery history again on reconnecting. EGO's app asked the cloud to "accelerate" every 4 min while open; what the cloud sent to the charger is unknown.

## Encryption (seen)
TLS 1.2. The charger offers only `AES256-SHA256`, `AES256-SHA`, `AES128-SHA256` and `AES128-SHA`, so the server needs an **RSA** certificate; ECDSA cannot work. A self-signed one is accepted. It sends the server name.

## Logging in again (seen)
The password is an Azure shared access signature. It is valid for one hour, and the charger replaces it after 48 minutes: it disconnects cleanly and logs in again within a second or so, without registering again (seen once, 48 min 1 s after the login before). This matches Microsoft's documentation for its device software. So a fixed user name and password on a normal broker cannot work, and a short disconnect is normal.

## Control
The charger listens for incoming messages, so commands are possible in principle. The app had no start, stop or charge-limit function for it. Its generic command call was only used for another product's lights. No charger command is known.

**Rule: never send guessed bytes to the charger.** It controls high-power lithium charging, and the same channel may carry settings or firmware commands.
