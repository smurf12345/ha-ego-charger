# EGO Charger for Home Assistant

The **EGO Charger** integration lets you monitor [EGO POWER+](https://egopowerplus.com/) battery chargers with Wi-Fi, and the batteries you charge on them, from Home Assistant.

EGO's old app and cloud service for these chargers are gone, but the charger still tries to report to them. This integration answers it on your own network and turns its reports into sensors. Nothing leaves your home.

> **Early version.** Tested with one real charger and two batteries. This is an unofficial project, not connected to EGO or Chervon.

**Contents:** [Supported devices](#supported-devices) · [What you get](#what-you-get) · [Prerequisites](#prerequisites) · [Installation](#installation) · **[Configuration](#configuration)** · [Connect the charger](#connect-the-charger-dns) · [Example](#example-automation) · [Known limitations](#known-limitations) · [Troubleshooting](#troubleshooting) · [Removal](#removing-the-integration)

| Charger | Battery |
| :---: | :---: |
 | <img width="210" height="804" alt="Screenshot 2026-12-22 131023" src="https://github.com/user-attachments/assets/aa962720-9449-4ae1-81f8-cc4f28a51583" /> | <img width="212" height="398" alt="Screenshot 2026-12-22 130945" src="https://github.com/user-attachments/assets/677ea7b6-04e8-4c04-afb3-f23b41ae3859" /> |

## Supported devices

| Device | Status |
|---|---|
| EGO POWER+ 700W charger, **CH7000** | Works |
| Other EGO chargers with Wi-Fi | Unknown. [Tell us how it goes](https://github.com/smurf12345/ha-ego-charger/issues/new?template=other-charger.yml) |
| Chargers without Wi-Fi | Not supported |

Batteries seen working: BA2242T (4.0 Ah), BA2800T (5.0 Ah) and BA5600T (10.0 Ah).

## What you can use it for

- Get a message when a battery is full, or see when it will be.
- See which batteries are wearing out: health compares what a battery holds now with what it held new.
- Keep track of how often each battery is charged and used.

It only monitors. No command to start, stop or limit a charge is known.

## What you get

Every charger and every battery becomes its own device, and appears by itself on its first report. Several chargers are fine.

### Charger

| Entity | Meaning |
|---|---|
| State | No battery, standby, charging, charged, battery cooling or error |
| Battery present, Charging, Problem | The same as on/off sensors |
| Battery on charger | Which battery is on it |
| Battery level, Charge held | How full the battery is, in percent and Ah |
| Charge complete at, Time remaining | [Estimate](#completion-estimate) of when the charge ends |
| Voltage, Current, Power, Temperature, Highest cell voltage | Live values |
| Last charge … | When the last charge finished, its length, Ah added, average current, temperature, and highest cell voltage at the start and end |
| Charge delivered, Charges completed | Counted since you installed the integration |
| Connected, Last report, First used | Diagnostics |
| Activity | [Event](#example-automation) for automations: *Battery inserted* and *Charge finished* |

The charger's own totals and a few values we don't understand yet are also there, turned off.

### Battery

| Entity | Meaning |
|---|---|
| Battery level, Charge held | Only while the battery is on a charger, otherwise *Unknown* |
| Battery Level (Last Known) | The last reading. It does not notice that you used the battery |
| Health, Full capacity, Rated capacity | What it holds now compared with new |
| Lifetime charges, uses and charging time | The battery's own counters |
| First used, Last used | |
| Charge received, Equivalent full cycles | Counted since you installed the integration |

Batteries are named by size, model and the last digits of their internal ID, such as *5.0 Ah BA2800T 1234*. That ID is not the serial number on the label. If you rename a battery on its device page, *Battery on charger* and the events use your name from the next report on.

### Completion estimate

A charge runs at a steady current first, then the current fades out. The integration calculates both parts and corrects the result at every report. It learns how each battery's current fades from that battery's last full charge.

In four recorded charges it was at most about 2 minutes off. The starting values were fitted to those same batteries, so expect more with yours, above all on the first charge. In the first live test, with a battery that started at 83% and had no learned curve yet, the first estimate was about 6 minutes early and the last ones 1 to 2 minutes.

### Data updates

The charger sends its data; Home Assistant can't ask for it.

| What | When |
|---|---|
| Normal reports | Every 5 minutes (every 5 seconds for the first 5 minutes after the charger connects) |
| Battery put on, charge finished | Within seconds |
| Battery taken off | At the next report, up to about 5 minutes later |

So the level of a battery you just put on can take up to 5 minutes to appear, and the state can say *Charging* for a few minutes after *Charge finished*.

## Prerequisites

1. **The charger is already on your Wi-Fi.** Connecting it without the old app is not solved yet.
2. **You can change DNS on your network,** in your router, firewall, AdGuard Home or Pi-hole.
3. **Home Assistant 2026.10 or newer.** Tested on 2026.12.
4. **Port 8883.** Chargers always use this port. Choose how they will reach Home Assistant:

| | Way | Choose it when | Tested with a real charger |
|---|---|---|---|
| A | **Direct** | Port 8883 on Home Assistant is free. The simplest | The same code as B, on another port |
| B | **Direct, with a [pass-through](passthrough/README.md)** | Mosquitto must keep port 8883, and you have another machine that is always on | Yes |
| C | **Through [Mosquitto](mosquitto/README.md)** (advanced) | Mosquitto must keep port 8883, and there is no other machine | Yes, on version 7.1.3 of the Mosquitto app |

The Mosquitto app uses port 8883 by default, even if none of your devices do. If you don't use encrypted MQTT, you can clear port 8883 under the app's **Configuration** > **Network**, restart the app and choose A. Ordinary MQTT on port 1883 keeps working.

## Installation

### From the Marketplace (recommended)

The Marketplace is built into Home Assistant 2026.11 and newer, so there is nothing to install first. Use this button to open EGO Charger in it:

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=smurf12345&repository=ha-ego-charger&category=integration)

1. The integration is not in the public catalog yet, so the Marketplace offers to add it as a custom repository. Accept that. It asks you to connect your GitHub account if you haven't already.
2. Select **Install**, check the version and select **Install** again.
3. If Home Assistant asks for a restart, restart it.

<details>
<summary>If the button doesn't work</summary>

1. Go to **Settings** > **Marketplace** and select **Add from link** at the top right.
2. Enter `https://github.com/smurf12345/ha-ego-charger` and select **Add**. If it asks for the type, choose **Integration**.
3. Open **EGO Charger** and select **Install**.
</details>

New versions appear under **Settings** > **Updates**. For a custom repository that can take up to two days, and the GitHub connection must stay in place.

### With HACS (Home Assistant 2026.10)

The Marketplace replaced [HACS](https://hacs.xyz/) in Home Assistant 2026.11. If you update from an older version, what you installed with HACS moves to the Marketplace by itself. On 2026.10, use HACS:

1. In HACS, open the menu with three dots at the top right and select **Custom repositories**.
2. Enter `https://github.com/smurf12345/ha-ego-charger`, choose the type **Integration** and select **Add**.
3. Search for **EGO Charger**, open it and select **Download**.
4. Restart Home Assistant.

### By hand

1. Download the [latest release](https://github.com/smurf12345/ha-ego-charger/releases/latest).
2. Copy its folder `custom_components/ego_charger` into the `custom_components` folder of your Home Assistant configuration.
3. Restart Home Assistant.

## Configuration

Once the integration is [installed](#installation), add it to Home Assistant with this button:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ego_charger)

<details>
<summary>Manual configuration steps</summary>

1. Go to **Settings** > **Devices & services**.
2. In the bottom right corner, select **Add integration**.
3. Search for **EGO Charger** and select it.
4. Follow the instructions on screen.
</details>

Setup first asks **How do chargers connect?** Follow the steps for the way you chose under [Prerequisites](#prerequisites):

| Way | Choose in setup | Port | DNS leads to |
|---|---|---|---|
| [A. Direct](#a-direct) | **Directly to this integration** | `8883` | Home Assistant |
| [B. Pass-through](#b-direct-with-a-pass-through) | **Directly to this integration** | `18883` | The other machine |
| [C. Mosquitto](#c-through-mosquitto) | **Through my Mosquitto broker** | Not asked | Home Assistant |

### A. Direct

1. Free port 8883 if the Mosquitto app has it: open the app, go to **Configuration** > **Network**, clear port 8883, save and restart the app.
2. Select the button above and choose **Directly to this integration**.
3. Leave **Port** at `8883` and **Accept charger IDs starting with** at `584348`. Select **Submit**.
4. [Set up DNS](#connect-the-charger-dns) so the name leads to **Home Assistant**.
5. Unplug the charger for 10 seconds.

### B. Direct, with a pass-through

Mosquitto is not changed. The other machine needs Python 3.11 or newer and must always be on.

1. Select the button above and choose **Directly to this integration**.
2. Set **Port** to `18883`. Leave **Accept charger IDs starting with** at `584348`. Select **Submit**.
3. Copy [`forward.py`](passthrough/forward.py) to the other machine and start it there, with Home Assistant's IP address:
   ```
   python3 forward.py 8883 HOME_ASSISTANT_IP 18883
   ```
4. [Set up DNS](#connect-the-charger-dns) so the name leads to **the other machine**.
5. Unplug the charger for 10 seconds. The script prints `connected` when it arrives.
6. Make the script [start at boot](passthrough/README.md#start-it-at-boot).

### C. Through Mosquitto

Advanced: a mistake can stop the broker, and with it all your MQTT devices. **Read the [Mosquitto guide](mosquitto/README.md) first**; it has the full commands and how to undo everything. In short:

1. Make sure the [MQTT integration](https://www.home-assistant.io/integrations/mqtt/) is set up, and back up the Mosquitto app.
2. Copy the login files from [`mosquitto/`](mosquitto) to `/share/mosquitto/`.
3. Check that the app has an **RSA** certificate, or make a separate one. Chargers can't use the newer ECDSA type.
4. In the app's configuration, turn on **customize**, save and restart the app. Check that your MQTT devices are back.
5. Select the button above and choose **Through my Mosquitto broker**. Leave **Accept charger IDs starting with** at `584348`. Select **Submit**.
6. [Set up DNS](#connect-the-charger-dns) so the name leads to **Home Assistant**.
7. Unplug the charger for 10 seconds.

### After any of them

The charger should appear within a few minutes, with no battery needed. If it doesn't, see [Troubleshooting](#no-charger-appears).

### Setup fields

| Field | What to enter |
|---|---|
| **Port** (A and B) | The port on Home Assistant where the integration listens. The charger itself always uses 8883, so another port only works with something that passes 8883 on to it |
| **Accept charger IDs starting with** | `584348` fits the known EGO chargers. To try another model, enter the start of its ID. A full ID allows only that charger, and an empty field allows any |

### Options

To change the accepted IDs later, go to **Settings** > **Devices & services** > **EGO Charger** and select **Configure**. To change the port or the way of connecting, open the menu with three dots next to the entry and select **Reconfigure**. Your chargers, batteries and the values counted since installation stay. Afterwards, change the DNS rule or the pass-through to match the new way.

## Connect the charger (DNS)

This is the DNS step in each walkthrough above. The charger looks up the name `global.azure-devices-provisioning.net`. You need to make that name lead to:
- **Home Assistant's** address, for A and C
- **the other machine's** address, for B

**Best: only for the charger.** Other devices in your home may use the same Microsoft service, and stop working if you redirect them too.

- **AdGuard Home:** add this under **Filters** > **Custom filtering rules**, with your own two addresses. The charger must ask AdGuard directly, not through the router, and must keep the same address.
  ```
  ||global.azure-devices-provisioning.net^$client=CHARGER_IP,dnsrewrite=NOERROR;A;TARGET_IP
  ```

**Basic: for the whole network,** if your equipment can't limit it to one device:

- **AdGuard Home:** **Filters** > **DNS rewrites**, with the name and the address.
- **Pi-hole:** **Settings** > **Local DNS records**, with the same two values.
- **Router or firewall:** look for *local DNS record*, *host override* or *static DNS*.

If another smart device stops working afterwards, undo this first.

If the charger is on a separate network (VLAN), let it reach that address on TCP port 8883.

> **Never open port 8883 to the internet.** The charger's login can't be checked, so anyone who reaches the port could send false readings.

## Example automation

This sends a message when a charge finishes. Replace the entity and the notify action with yours.

```yaml
alias: EGO battery is full
triggers:
  - trigger: state
    entity_id: event.ego_charger_1234_activity
    not_from: unavailable
    not_to: unavailable
conditions:
  - condition: state
    entity_id: event.ego_charger_1234_activity
    attribute: event_type
    state: charge_finished
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: Battery full
      message: >-
        {{ trigger.to_state.attributes.battery }} is done:
        {{ trigger.to_state.attributes.added_ah }} Ah in
        {{ (trigger.to_state.attributes.seconds / 60) | round }} minutes.
```

*Activity* has these attributes:

| Attribute | Battery inserted | Charge finished |
|---|---|---|
| `event_type` | `battery_inserted` | `charge_finished` |
| `battery`, `battery_id`, `model` | Name, internal ID and model | The same |
| `added_ah`, `seconds` | | Charge added and length |

## Known limitations

- Monitoring only: the charger can't be controlled.
- Setting up the charger's Wi-Fi is not possible with this integration.
- Lifetime counters are missing for some batteries, which send them in a form we can't read yet.
- Health appears once a battery has been put on the charger while the integration is running.
- A full battery that you put on doesn't count as a charge.
- The completion estimate does not foresee pauses to cool the battery.
- The states *Battery cooling* and *Error* have not been seen on a real charger yet.
- Two real chargers at once have not been tested, only simulated ones.

How sure we are of each value: [docs/protocol.md](docs/protocol.md).

## Troubleshooting

### Setup says the port is in use

Something else on Home Assistant uses it, most often the Mosquitto app. See [Prerequisites](#prerequisites) for the three ways around that.

### No charger appears

1. Wait 6 minutes, or unplug the charger for 10 seconds.
2. Check DNS. From a computer on the charger's network, look up `global.azure-devices-provisioning.net`; the answer must be the address you chose. With a rule for the charger only, look in the log of your DNS server instead.
3. Look in the Home Assistant log for *Refused a login*. That is a charger with another ID. You can allow it under **Configure**.
4. With the pass-through, check that it prints `connected`.

### The charger is not back after a restart of Home Assistant

It usually reconnects within 1 to 5 minutes. If it takes longer than 15 minutes, unplug it for 10 seconds.

### Reporting a problem

[Open an issue](https://github.com/smurf12345/ha-ego-charger/issues) and add the diagnostics: **Settings** > **Devices & services** > **EGO Charger**, menu with three dots, **Download diagnostics**. The IDs of your charger and batteries are already replaced in that file.

**Enable debug logging** in the same menu also logs every raw message. Those contain your real IDs, so remove them before you share a log.

## Removing the integration

1. Go to **Settings** > **Devices & services** and select **EGO Charger**.
2. Select the menu with three dots, then **Delete**.
3. Remove the DNS rule you added.
4. If you used them, stop the [pass-through](passthrough/README.md), or undo the [Mosquitto](mosquitto/README.md#undo) changes.
5. Go to **Settings** > **Marketplace**, open **EGO Charger** and uninstall it. On Home Assistant 2026.10, open it in HACS, select the menu with three dots, then **Remove**. Restart Home Assistant.

To remove only a battery or charger you no longer have, open its device page and select **Delete** in the menu. It comes back if it reports again.

## Contributing

Most wanted: [reports from other EGO chargers](https://github.com/smurf12345/ha-ego-charger/issues/new?template=other-charger.yml), and from homes with more than one.

Ideas for later: Wi-Fi setup without the old app, and lifetime counters for all batteries.

<details>
<summary>Running the tests</summary>

```
uv venv --python 3.14 && uv pip install 'pytest-homeassistant[bluetooth]==2026.12.3'
uv run --no-project pytest
```
`tests/broker/` tests the Mosquitto files against the real app software, and runs a throwaway Home Assistant (Linux, no root needed). `tests/replay.py` replays recordings; they hold real IDs, so never commit them.
</details>

## License

[MIT](LICENSE)
