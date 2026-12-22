# Pass-through: keep port 8883 on Mosquitto without changing it

The charger only connects to port 8883. If Mosquitto has that port on Home Assistant, another machine that is always on (a Raspberry Pi, NAS or server) can take the charger's connection and pass it on, unchanged, to a free port on Home Assistant.

```
charger --8883--> other machine --18883--> EGO Charger integration
```

Mosquitto's logins and certificate stay as they are. The price is a second machine: while it is off, the charger is offline. This is the setup that has been used with a real charger.

## Set it up
1. In Home Assistant, add **EGO Charger**, choose *Directly to this integration*, and set the port to `18883`.
2. Copy `forward.py` to the other machine and try it (Python 3.11 or newer, no root needed):
   ```
   python3 forward.py 8883 HOME_ASSISTANT_IP 18883
   ```
3. In the DNS step of the main guide, use the **other machine's** address instead of Home Assistant's.
4. Unplug the charger for 10 seconds. The script prints `connected` when it arrives.

## Start it at boot
On Linux with systemd, put the script in `/opt/ego-charger/` and save this as `/etc/systemd/system/ego-charger-forward.service`:
```
[Unit]
Description=Pass the EGO charger on to Home Assistant
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 /opt/ego-charger/forward.py 8883 HOME_ASSISTANT_IP 18883
Restart=always
RestartSec=5
DynamicUser=yes

[Install]
WantedBy=multi-user.target
```
Then: `sudo systemctl enable --now ego-charger-forward`

Several chargers can share one pass-through. Don't open either port to the internet.
