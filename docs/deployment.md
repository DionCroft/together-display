# Deployment and provisioning

Run one bridge and one authenticated broker for both homes. Each display opens an outbound connection. The loopback demo uses a private ephemeral broker for local development. Use the [Mosquitto example](../examples/mosquitto.conf) and [topic ACL](../examples/mosquitto.acl) for a TLS deployment.

1. Configure a DNS name and certificate trusted by the bridge and displays. The broker presents a full certificate chain. Use a stable hostname in both the deployment JSON and firmware URI.
2. Provision three independent random passwords using the broker's `mosquitto_passwd`. Create the password file the first time with `mosquitto_passwd -c /etc/mosquitto/passwd bridge`. Add `display-a` and `display-b` with `mosquitto_passwd /etc/mosquitto/passwd display-a` and the same command for B. Restrict filesystem access to those files. Rename topic ACLs and provisioning IDs together when using custom identities.
3. Copy [bridge.example.json](../examples/bridge.example.json) into a private configuration directory, set the broker DNS name and configure the two participants, unique locations and relevant TfL line names. Configure the bridge environment with its own `TOGETHER_MQTT_PASSWORD`. The service reads environment variables at startup. A custom CA PEM path can be set in `ca`.
4. On the service host, install Python 3.11 or newer and run the bridge from the checkout:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m services.together.bridge --config /etc/together/bridge.json \
    --db /var/lib/together/board.sqlite3 --feed-dir /var/lib/together/feeds
```

Supply each device's `weather` name, latitude and longitude in the bridge configuration. Use `--live-briefing` in place of `--feed-dir` to let the bridge refresh Open-Meteo and TfL itself. `TOGETHER_TFL_APP_KEY` is optional.

A supervisor can start that command after networking. For systemd, use a dedicated unprivileged `together` user, `WorkingDirectory=/opt/together-display`, `EnvironmentFile=/etc/together/bridge.env`, `StateDirectory=together`, and `Restart=on-failure`. Grant the feed exporter permission to replace source files and the bridge read access. Keep both home coordinates and all credentials in private deployment settings.

### Local phone note form

To enable the phone form on a bridge, copy [phone.example.json](../examples/phone.example.json) to a private `device.local.phone.json`. Set `bind` to the bridge host's private IPv4 address and generate a separate token per permitted display with `python -c "import secrets; print(secrets.token_urlsafe(18))"`. Keep that file private. Add `--phone-config /path/to/device.local.phone.json` to the bridge command. Each link is `http://<bind>:<port>/send/<token>`. It grants permission to pin a note as the matching participant, so share it only with intended people. Use a trusted private network. If a phone is in another home, it needs a private route to that bridge.

For a simulator, `--phone-access` generates the two links for the session automatically. The Windows host and its network must allow the phone to reach the selected listener.

Each display is provisioned separately using `firmware/include/device.local.hpp` with its own MQTT identity, participant name and POSIX timezone. Leave the Wi-Fi name and password blank to let the person at that home enter them locally using **Connect → Set up Wi-Fi**. Set `TD_SAVE_DEVICE_CONFIG` to 1 for the USB commissioning build so a later OTA update keeps the broker, identity and update settings. Keep the resulting binaries private when credentials are compiled in. The demo already generates isolated credentials and does not need this provisioning. See the [firmware instructions](../firmware/README.md).

For a running SQLite backup use the SQLite backup API or `sqlite3 /var/lib/together/board.sqlite3 ".backup /secure/path/together.sqlite3"`. Keep the whole database, including command receipts. To restore, stop the service and replace the database with a consistent backup. Clear the displays' local board snapshot only if its cached revision exceeds the restored one, preserving `/outbox.json` and BLE NVS. Keep provisioning IDs stable when replacing a device.

If a display says **Offline**, check Wi-Fi, NTP, certificate dates and hostname, then username, password and exact ACL paths. A live broker alone does not prove the bridge is connected. If a request remains queued, inspect the bridge service and reconnect the display. For briefing status, check the exporter's exit code and timestamped source files. A missing feed can coexist with a working board. Local lighting runs independently of Wi-Fi and MQTT.
