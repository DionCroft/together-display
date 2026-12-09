# Together Display

[![Firmware checks](https://github.com/DionCroft/together-display/actions/workflows/firmware.yml/badge.svg?branch=main)](https://github.com/DionCroft/together-display/actions/workflows/firmware.yml)
[Latest signed firmware](https://github.com/DionCroft/together-display/releases/latest)

Two small touchscreens for staying in touch between homes. Pin a note, check the London commute, or dim the lamp beside you. Each display controls its own Philips Hue bulb directly over Bluetooth.

![Desktop simulator showing a pinned note in the Petal theme and fixture weather and train times in the Focus theme](docs/images/demo-preview.png)

| View | What you can do |
| --- | --- |
| **Board** | Pin notes, open Discord photos, send quick replies and mark items **Seen** while they stay pinned. |
| **Briefing** | Check local weather, TfL disruptions and the next trains for a saved commute. Each source shows its own freshness. |
| **Room** | Control Hue power, brightness and supported white temperature. Choose Petal, Focus or Dark and set quiet hours. |
| **Remind** | Schedule a reminder for one home or both. |
| **Connect** | Set up Wi-Fi by QR, pause or restore your saved Wi-Fi, open the optional phone note form and check for signed updates. |

## Try it without hardware

Use Python 3.11–3.13 with Tkinter. If `python -m tkinter` fails, install Tk support for your Python distribution. The demo runs an isolated loopback MQTT broker and uses labelled briefing fixtures.

**Windows PowerShell**

```powershell
$scratch = Join-Path ([System.IO.Path]::GetTempPath()) 'together-display-demo'
py -3.12 -m venv "$scratch/venv"
$python = "$scratch/venv/Scripts/python.exe"
& $python -m pip install -r requirements-demo.txt
& $python -m tools.demo --fixtures --scratch $scratch
```

**macOS or Linux**

```sh
scratch="$(mktemp -d)"
python3 -m venv "$scratch/venv"
"$scratch/venv/bin/python" -m pip install -r requirements-demo.txt
"$scratch/venv/bin/python" -m tools.demo --fixtures --scratch "$scratch"
```

On Display A, pin **Home by seven**. On Display B, select it and tap **Seen**. Both windows keep the note pinned. The [demo guide](docs/demo.md) covers reconnects, retries, live briefing data and QR options.

## Run physical displays

The Guition ESP32-4848S040 profile targets a 480 × 480 touchscreen with USB-C at the bottom. The bridge runs on a host with SQLite and an authenticated TLS MQTT broker. Displays connect to it from their own Wi-Fi networks, and each has its own MQTT credentials. [Architecture](docs/architecture.md) · [Deployment and provisioning](docs/deployment.md)

| Verified on hardware | Scope |
| --- | --- |
| Shared notes and Seen in both directions, a Discord photo and signed OTA | Two physical displays on the same home Wi-Fi, with Display B using the remote MQTT route. The partner’s home network still needs its own check. |
| Local Hue control | Display B with a Hue LCA001. See the [hardware test record](docs/hardware-bringup.md#local-hue-bluetooth) for the specific checks. |
| Sensor-free operation | Displays boot with the BME688 interface disabled. Room shows **Sensor not connected**. |

## Documentation

- [Firmware build, Wi-Fi setup and Hue pairing](firmware/README.md)
- [Signed over-the-air updates](docs/ota.md)
- [Discord commands and the Discord-Debrief handoff](docs/discord-integration.md)
- [MQTT topics and the board protocol](docs/protocol.md)
- [Hardware checks](docs/hardware-bringup.md) and the [future BME688 breakout](hardware/bme688-breakout/README.md)

## Verification

With the demo and Discord dependencies installed, run:

```sh
python -m unittest discover -s tests -v
python -m tools.demo --verify
```

GitHub Actions runs these checks and builds the portable, Guition panel-check and Guition application targets. The signed release job publishes a credential-free image for the Guition application. [Build and release workflow](.github/workflows/firmware.yml)
