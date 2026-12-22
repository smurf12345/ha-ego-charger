# EGO Charger for Home Assistant

Local monitoring for EGO Power+ battery chargers with Wi-Fi. EGO's old app and cloud service are gone, but the charger still tries to report. This integration answers it and turns the reports into sensors. Nothing leaves your network.

**Status: early.** Tested in Home Assistant with one real charger, the 700 W **CH7000**, and three batteries, using the pass-through way of connecting (step 3). The Mosquitto way, and several chargers at once, have only been tested with simulated chargers. Unofficial, and not connected to EGO or Chervon.

It only monitors. No start, stop or charge-limit command is known.

## What you get
**Each charger:** state, battery level, voltage, current, power, charge held, when the charge should be complete, temperature, which battery is on it, and the last charge (when, how long, how much). Several chargers are fine; each appears by itself on its first report.

**Each battery,** whichever charger it is on: battery level and charge held while it is on a charger, the last known level, health, full and rated capacity, lifetime charges and uses, charging time, first and last use, and equivalent full cycles counted from installation.

**For automations:** the *Activity* event fires on *Battery inserted* and *Charge finished*, both within seconds.

Good to know:
- *Charge complete at* and *Time remaining* are estimates, corrected at every report. Checked against four charges (4, 5 and 10 Ah) they were at most about 2 minutes off, but the formula was fitted to those same batteries, so expect more with yours. After each full charge the integration learns how that battery's current fades. Pauses to cool down are not foreseen.
- A battery's *Battery level* and *Charge held* are *Unknown* when it is not on a charger, because nothing can read it then. *Battery Level (Last Known)* keeps the last reading, so it does not notice use.
- Batteries are named by size, model and the last digits of their internal ID, such as *5.0 Ah BA2800T 1234*. That ID is not the serial number on the label. The size appears with the first report.
- Rename a battery on its device page and *Battery on charger* and the events use your name, from the next report on.
- The charger normally reports every 5 minutes. Removing a battery is only noticed at the next report. So the state can say *Charging* for a few minutes after *Charge finished*.
- Health appears after a battery has been put on the charger once while this is running.
- Lifetime counts are missing for some batteries, which send them in a form we can't read yet.
- How sure we are of each value: [docs/protocol.md](docs/protocol.md).

## Before you start
1. **The charger must already be on your Wi-Fi.** Setting up Wi-Fi without the old app is not solved yet.
2. **You must be able to change DNS on your network,** in the router, firewall, AdGuard Home or Pi-hole (step 2).
3. **Port 8883 on Home Assistant** must be free, or you use one of the two other ways in step 3. The charger's port cannot be changed.

## 1. Install
In HACS, add this repository as a custom repository (type *Integration*), install *EGO Charger* and restart Home Assistant. Or copy `custom_components/ego_charger` into your `custom_components` folder.

## 2. Send the charger to Home Assistant
The charger looks up `global.azure-devices-provisioning.net`. That name must lead to your Home Assistant's IP address. Give both devices a fixed address first.

**Best: only for the charger.** Other devices in your home may use the same Microsoft service, and would stop working if you redirect them too.

- **AdGuard Home:** Filters > Custom filtering rules. The charger must ask AdGuard directly, not through the router.
  ```
  ||global.azure-devices-provisioning.net^$client=CHARGER_IP,dnsrewrite=NOERROR;A;HOME_ASSISTANT_IP
  ```

**Basic: for the whole network.** If your equipment can't limit it to one device:
- **AdGuard Home:** Filters > DNS rewrites: the name above, and Home Assistant's address.
- **Pi-hole:** Settings > Local DNS records: the same two values.
- **Router or firewall:** look for *local DNS record*, *host override* or *static DNS*.

If another smart device stops working afterwards, this is the first thing to undo.

If the charger is on a separate network (VLAN), allow it to reach Home Assistant on TCP port 8883. **Never open port 8883 to the internet:** the charger's login can't be checked, so anyone who reaches the port could send false readings.

Then unplug the charger for 10 seconds.

## 3. Add the integration
Settings > Devices & services > Add integration > **EGO Charger**.

| Choice | When |
|---|---|
| **Directly to this integration** | Nothing else uses port 8883 on Home Assistant. Choose this if you can |
| **Directly, on port 18883, with a pass-through** | Mosquitto must keep port 8883, and you have another machine that is always on. Mosquitto is not touched: [how](passthrough/README.md) |
| **Through my Mosquitto broker** | Mosquitto must keep port 8883, without a second machine. Advanced, and only tested with simulated chargers: [read this first](mosquitto/README.md) |

If setup says the port is in use, it is usually the Mosquitto app. If none of your devices use encrypted MQTT, clear port 8883 under the app's *Configuration > Network* and restart it. Ordinary MQTT on 1883 keeps working.

**Accept charger IDs starting with** is filled in with `584348` ("XCH"), which fits the known EGO chargers. Change it under *Configure* to try another EGO model, enter a full ID to allow just one charger, or clear it to accept any ID. A refused charger's ID is in the Home Assistant log.

## If no charger appears
1. Wait 6 minutes, or unplug the charger for 10 seconds.
2. From a computer on the charger's network, look up `global.azure-devices-provisioning.net`. With a charger-only rule, check the DNS server's log instead: the answer must be Home Assistant's address.
3. Look for *Refused a login* in the Home Assistant log. That is a charger with a different ID; see the option above.
4. Turn on debug logging for the integration and look for connections. It also logs every raw message, which contains the IDs of your charger and batteries: remove those before sharing a log.

## Help wanted
- **Other EGO chargers:** open an issue with the *Another EGO charger* form.
- **Two real chargers at once:** only tested with simulated ones.

## Later
- Wi-Fi setup without the old app: the message format is known, but it is untested. Probably a small script for a laptop connected to the charger's own hotspot.
- Lifetime counts for all batteries, and seeing real cooling and error states.

## Development
```
uv venv --python 3.14 && uv pip install 'pytest-homeassistant[bluetooth]==2026.12.3'
uv run --no-project pytest
```
`tests/broker/` tests the Mosquitto files against the real app software, and runs a throwaway Home Assistant (Linux, no root needed). `tests/replay.py` replays recordings; they hold real IDs, so never commit them.

MIT license.
