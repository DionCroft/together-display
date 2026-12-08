# Together Display

Together Display is a shared pinned-note board for two ESP32-S3 touch displays, with a weather and TfL briefing and local Hue BLE lighting. SQLite owns the board. The two desktop demo windows use the same MQTT protocol as the ESP32 application.

## Run the two-display demo

Run from the repository root in PowerShell with Python 3.11–3.13 and Tkinter. The standard Windows Python installer includes Tkinter. The launcher starts an authenticated loopback broker and bridge on a free local port and opens Display A and Display B.

```powershell
$scratch = 'E:\Temp\viper\together-display-demo'
New-Item -ItemType Directory -Force $scratch | Out-Null
$env:TEMP = $env:TMP = $env:TMPDIR = $scratch
$env:PYTHONDONTWRITEBYTECODE = '1'
py -3 -m venv "$scratch\venv"
$python = "$scratch\venv\Scripts\python.exe"
& $python -m pip install --cache-dir "$scratch\pip-cache" -r requirements-demo.txt
& $python -m tools.demo --scratch $scratch
```

1. Wait for both displays to say **Connected**. Click **Home by seven** on A, or type it and click **Pin**.
2. Select the note on B and click **Seen**. Both displays keep it pinned and A shows **Seen by B**.
3. Click **Disconnect** on B, then **Restart bridge** on A. Click **Reconnect** on B. The same note and acknowledgement return. Click **Retry last request** on A to resend its original create ID. The board still shows one copy.
4. To try offline composition, disconnect B, pin a second note, and reconnect. B shows it as queued until the bridge accepts it. To archive the original note, select it on A and click **Archive**.
5. Open **Briefing** on either window for live Open-Meteo weather and TfL line status. Both start with central London weather. The TfL card lists affected lines first, good service below, and any lines without a status separately. Scroll for the full list. **Room** has simulated lighting and reports **Sensor not connected**.

6. Tap **On my way** to pin a quick note, or **Free to talk · 1h** to post an expiring status. Select it on the other display and tap **Seen**. The status expires an hour after acceptance by the bridge.
7. In **Remind**, enter a message and date/time, choose one or both homes, and select **Schedule**. Due reminders show a count on the intended display. Each intended person can tap **Seen**. The sender can see acknowledgement in the reminder card.
8. In **Room**, try **Read**, **Relax** and **Night** (80%, 32% and 8%). Edit the local quiet-hours start and end and select **Save**. Each simulated display reports whether its schedule is active. **Theme** offers Petal (paper and lavender), Focus (sage) and Dark (amber on dark surfaces). Each display saves its own choice. On supported physical displays, quiet hours reduce the backlight to at most 15% and then restore the chosen brightness.

The briefing shows when each provider was fetched and the weather model time separately. A failed refresh leaves the last successful value marked stale, or shows unavailable until the first successful fetch. [Open-Meteo forecast API](https://open-meteo.com/en/docs) · [TfL Unified API](https://api-portal.tfl.gov.uk/)

Copy [locations.example.json](examples/locations.example.json) to an ignored local file for the two homes. Set the public-facing weather label, latitude, longitude, timezone and selected TfL line names for each display. Set the saved commute's display label, TfL stop ID, up to three API line IDs, `inbound` or `outbound` and its readable direction. Both samples use Stratford Central westbound. **Next trains** shows the two soonest predictions and the saved route's status, and flags stale or missing predictions. Set `commute` to `null` for a display with no saved commute. The sample quiet hours are 22:30–07:00 local time. Open-Meteo receives the coordinates used for weather. City or neighbourhood coordinates are enough for this view.

```powershell
Copy-Item examples/locations.example.json locations.local.json
& $python -m tools.demo --scratch $scratch --locations locations.local.json
```

Use `--fixtures` for the offline visual demo, or `--feed-dir <directory>` to use the existing Discord-Debrief structured weather and line-status exports. Arrival predictions require direct live TfL fetching or demo fixtures. Closing both windows stops the broker and bridge and removes that session's isolated state.

To verify the board over MQTT without provider access, or check live data on both displays, run:

```powershell
$env:TOGETHER_TEST_SCRATCH = $scratch
& $python -m pip install --cache-dir "$scratch\pip-cache" -r requirements-discord.txt
& $python -m unittest discover -s tests -v
& $python -m tools.demo --verify --scratch $scratch
& $python -m tools.demo --verify-live --scratch $scratch
```

## Scan from a phone

Start the simulator with phone access enabled. Select **Connect** on either display, then scan **Send a note** from a phone that can reach the computer on the same private network. The note is pinned on the shared board as that display's participant. The same page links to **Schedule reminder** for one or both homes. Use `--phone-access <LAN_IP>` to select a local interface if needed.

```powershell
& $python -m pip install -r requirements-demo.txt
& $python -m tools.demo --scratch $scratch --phone-access
```

For a **Join Wi-Fi** QR, copy [wifi-qr.example.json](examples/wifi-qr.example.json) to `device.local.wifi.json` and set the room's guest network details. Then run:

```powershell
& $python -m tools.demo --scratch $scratch --phone-access --wifi-qr device.local.wifi.json
```

**Join Wi-Fi** connects the scanning phone to the configured network. Show this QR only to intended people since it encodes the network password. The note form is for a trusted private network and stays up while the demo is running.

## Use the real service and displays

- [Deployment and provisioning](docs/deployment.md) covers the TLS broker, bridge, private settings and recovery.
- [Discord-Debrief integration](docs/discord-integration.md) covers the source handoff, the separate upstream patch, fixture replay and optional Discord slash commands.
- [Automatic updates](docs/ota.md) covers the signed release channel and first USB commissioning.
- [Protocol](docs/protocol.md) documents delivery, notes, retention and offline behaviour.
- [Firmware](firmware/README.md) covers cross-compilation and the USB display and Hue bring-up path.
- [Hardware bring-up](docs/hardware-bringup.md) lists the exact PCB and bulb evidence needed. The [BME688 breakout](hardware/bme688-breakout/README.md) is a future hardware project. Environmental sensing remains disabled until the breakout is fitted and verified. The Room view shows sensor absence. Room comfort trends depend on real sensor readings.

The repository is private during live commissioning. Before a public release, verify Discord and Wi‑Fi OTA on a provisioned display, review tracked files and history for private material, and select a licence that grants the intended reuse. Retain the third-party licences when distributing dependencies.
