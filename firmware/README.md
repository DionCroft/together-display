# ESP32-S3 firmware

The application uses Arduino-ESP32 2.0.17 on PlatformIO Espressif32 6.10.0, LVGL 8.3.11, NimBLE-Arduino 2.3.6 and ArduinoJson 7.4.2. Guition targets use Arduino_GFX v1.2.9 (commit `20d9ad25557e6d07668ad2192395a6058092af1c`) and TAMC_GT911 1.0.2. This keeps the Arduino/LVGL major versions and the panel API from Guition's demo. The demo archive bundled LVGL 8.3.0-dev and Arduino_GFX 1.2.9. The version-pinned application layout and driver profile are separate.

| Environment | What it builds |
| --- | --- |
| `portable` | ESP32-S3 application with a no-op LVGL flush and no GPIO or touch assignments |
| `guition-panel-check` | ST7701 + GT911 driver, 480 × 480 panel and four-corner touch test |
| `guition-4848s040` | Full Board, Briefing, Room, Remind and Connect application with the candidate Guition panel profile |

From the repository root, with PlatformIO Core on PATH:

```powershell
$scratch = Join-Path ([System.IO.Path]::GetTempPath()) 'together-display-firmware'
New-Item -ItemType Directory -Force $scratch | Out-Null
$env:TEMP = $env:TMP = $env:TMPDIR = $scratch
$env:PLATFORMIO_CORE_DIR = "$scratch\pio"
$env:PLATFORMIO_BUILD_DIR = "$scratch\build"
$env:PLATFORMIO_LIBDEPS_DIR = "$scratch\libdeps"
pio run -d firmware -e portable -e guition-panel-check -e guition-4848s040
```

The physical profile is for the Guition `ESP32-4848S040` family from the manufacturer demo. Verify the actual units before selecting it. Follow the [hardware bring-up](../docs/hardware-bringup.md) sequence to identify the board, run its factory demo, and use the touch-check build.

The Guition profile turns the picture 90° anticlockwise so the case can sit with its USB-C edge at the bottom. Touch follows the same orientation in the application and in the panel check.

## Configure each display

Copy `include/device.local.example.hpp` to `include/device.local.hpp`. Set each display's name, matching broker device/board/location IDs, participant IDs, Wi-Fi credentials, TLS broker hostname and trusted CA PEM. Set quick reply text and POSIX timezone for the home. The SDK validates certificates and hostnames. It starts MQTT once an NTP clock is available. Before synchronization, local actions and cached values work, and age is labelled unavailable.

On a freshly provisioned device, set `TD_FORMAT_STORAGE_IF_MISSING` to 1 for the first boot to initialize LittleFS if mounting fails. Set it back to 0 before later updates to preserve a damaged but potentially recoverable outbox. Stop if a previously provisioned device reports **Storage unavailable**. LittleFS holds the queued board requests and last board and feed snapshots. It writes when a user queues an operation, the result resolves it, or a board revision advances. Briefing changes update the screen immediately and are saved to flash at most every five minutes. Brightness adjustments and lamp commands do not write flash. NimBLE manages the bond in NVS.

In **Remind**, choose the intended home and a delay of 5 minutes to 24 hours. If queued offline, the delay starts when the bridge accepts it. A due count appears in the display header for pending reminders. The phone form supports a future local date and time. **Free to talk** posts a one-hour status that either display can acknowledge.

The Room view's **Read**, **Relax** and **Night** buttons set 80%, 32% or 8% on a connected dimmable bulb. Quiet hours use the display's local clock. Use **Start −/+** and **End −/+** to adjust the times in 15-minute steps. The enabled setting and times save locally in NVS. The defaults are 22:30 and 07:00, or set `TD_QUIET_START_MINUTE` and `TD_QUIET_END_MINUTE` in the private header. On the Guition profile, quiet hours cap the backlight at 15% and restore the user's brightness when they end.

The built-in LVGL Montserrat font provides basic Latin text and a fixed subset of other symbols. The keyboard covers basic Latin and common punctuation. A received glyph missing from the font, including most emoji, renders as `?`; the canonical note keeps the original UTF-8 text. The firmware defaults to `Sensor not connected` without wiring, an I²C environmental driver, or a BSEC dependency.

## Connect view

Use **Connect → Set up Wi-Fi** to join or change the display's home network without rebuilding its firmware. On a provisioned display with no saved Wi-Fi, the Connect tab opens at boot. Scan the QR with the phone camera and accept the temporary `Together-…` Wi-Fi network. Enter the home 2.4 GHz Wi-Fi name and WPA2 Personal password in the setup form. If the form does not open, stay connected to the temporary network and visit `http://192.168.4.1` in a browser.

Use **Disconnect Wi-Fi** to turn off Wi-Fi on a provisioned display. The display retains the saved network and Room lighting still uses Bluetooth. **Reconnect Wi-Fi** or a display reboot restores normal Wi-Fi operation.

The display saves new credentials in NVS after joining and getting an IP address. Cancelling, waiting five minutes without submitting, or entering credentials that cannot connect closes the setup network and restores the previous Wi-Fi settings. If the Connect tab says **Wi-Fi connected** while the header remains **Offline**, check the broker route, time and credentials. USB commissioning still supplies the display's identity, broker and OTA trust. Later signed updates preserve the saved Wi-Fi.

Set `TD_PHONE_URL` in each display's private header to the corresponding note-form URL from [local phone setup](../docs/deployment.md). The phone must be able to reach the bridge on the private network. Set `TD_WIFI_JOIN_QR` to an optional complete `WIFI:` payload, for example `WIFI:S:Example Guest;T:WPA;P:placeholder-password;;`. Use the appropriate Wi-Fi QR escaping for special characters. The **Guest Wi-Fi** button displays a code for the scanning phone to join the guest network. Keep the firmware image and private header private if they contain these values. [ZXing Wi-Fi QR format](https://github.com/zxing/zxing/wiki/Barcode-Contents#wifi-network-config-android-ios-11)

## Appearance and photos

Choose **Petal**, **Focus** or **Dark** from **Room**. Each choice is stored in NVS. An incoming photo pin uses **Open photo** and can be acknowledged inside the viewer. A board can re-open its latest cached photo while offline. Guition builds use PSRAM for the decoded photo.

See [automatic updates](../docs/ota.md) for private per-device configuration and signed over-the-air releases from `main`.

## Local Hue commissioning

Hue BLE here uses the community GATT reference [HueBLE](https://hueble.readthedocs.io/en/latest/api/backend.html).

1. Power the nearby Bluetooth-capable Hue bulb. In the Philips Hue app, use **Settings → Voice Assistants → Amazon Alexa → Make Discoverable** for that light. This opens a Bluetooth pairing window. [Hue BLE pairing guidance](https://www.home-assistant.io/integrations/hue_ble/)
2. On the display, open **Room → Find Hue bulb** and select the room's bulb. If several have the same name, compare the last two address bytes with a Bluetooth scanner or temporarily switch off the other nearby bulbs.
3. Wait for **Hue connected** and try **Turn on**, **Turn off**, and lamp brightness. The display saves the bulb after encrypted bonding and a successful state read. Repeat independently on each display.

The Room view shows the model and firmware where the bulb reports them. White temperature appears when the characteristic supports it and the bulb reports a valid range. Sliders send on release and queued lamp actions expire rapidly. The display uses a separately saved bulb address for direct Bluetooth control regardless of MQTT or internet connectivity.

For manual USB provisioning, `TD_HUE_ADDRESS` and `TD_HUE_ADDRESS_TYPE` are fallbacks when there is no on-device selection. `TD_HUE_SIMULATED=1` explicitly selects labelled local simulation. If a bond is rejected or the bulb changes, make it discoverable and repeat the scan. A rejected pairing keeps the previous bulb selection. If its local bond must be removed, use `TD_HUE_FORGET_BOND=1` for a single provisioning boot. Restore the flag to 0 before recommissioning. Bulbs with rotating Bluetooth addresses may require a different commissioning method.

After pairing, check the controls without internet access and after separately power cycling the display and bulb. Record the tested model and firmware using the [hardware checklist](../docs/hardware-bringup.md).
