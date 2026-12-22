# Chargers through the Mosquitto app (advanced)

Lets chargers log in to the Home Assistant **Mosquitto broker** app, so it can keep port 8883. If you can free port 8883 instead, do that: it is simpler and an app update can't break it.

**Read this first**
- A mistake here can stop the broker, and with it every MQTT device you have. Make a backup, and do it when you have time to undo it.
- Tested with version **7.1.3** of the app and a real charger. The files repeat some of the app's own settings, so **check for a new version of these files when the app gets a major update**.
- It needs an **RSA** certificate on port 8883. The charger can't connect to the newer ECDSA type, which Let's Encrypt often issues.
- A charger's password can't be checked. Anyone on your network who knows the name pattern can log in as a charger. The files limit such a login to its own charger topics: it can't read or control anything else.

## Install
1. Copy `ego_charger.conf` and the `ego_charger` folder into `/share/mosquitto/`:
   ```
   /share/mosquitto/ego_charger.conf
   /share/mosquitto/ego_charger/user.js
   /share/mosquitto/ego_charger/superuser.js
   /share/mosquitto/ego_charger/acl.js
   ```
2. Check your certificate: `openssl x509 -in /ssl/fullchain.pem -noout -text | grep "Public Key Algorithm"`. If it says `rsaEncryption`, skip to step 4.
3. Otherwise make a separate one for MQTT:
   ```
   openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=mqtt" -keyout /ssl/mqtt_rsa_key.pem -out /ssl/mqtt_rsa_cert.pem
   ```
   In the app's configuration, set *certfile* to `mqtt_rsa_cert.pem` and *keyfile* to `mqtt_rsa_key.pem`. This applies to every encrypted MQTT connection (8883 and 8884). Devices that verify your present certificate will refuse this one.
4. In the app's configuration, set *customize* to `active: true`, `folder: mosquitto`. Restart the app and read its log.
5. Check that your MQTT devices are back. Then add the integration and choose *Through my Mosquitto broker*.

## Undo
Set *customize* `active: false`, put back *certfile* and *keyfile*, and restart the app.

## Other EGO models
The integration's *Accept charger IDs starting with* field does not reach the broker. To accept IDs that don't start with `584348`, change that part of the pattern in both `user.js` and `acl.js`, then restart the Mosquitto app. Keep the pattern as narrow as you can: it decides who gets in without a checked password.
