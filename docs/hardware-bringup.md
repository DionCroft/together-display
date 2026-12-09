# Hardware bring-up

The bring-up started with AliExpress item [1005008214679682](https://www.aliexpress.com/item/1005008214679682.html). It matches the advertised Guition/Jingcai `ESP32-4848S040` family. The rear PCB photograph of the first unit shows the Guition logo and ESP32-4848S040 silkscreen. A separate PCB revision and LCD flex part number were not legible. The candidate profile was derived from the manufacturer `4.0_LvglWidgets` Arduino demo in `4.0inch_ESP32-4848S040.zip`. The [vendor data pack](http://pan.jczn1688.com/directlink/1/ESP32%20module/4.0inch_ESP32-4848S040.zip) is also available as a [SpotPear mirror](https://cdn.static.spotpear.com/uploads/picture/learn/ESP32/ESP32-S3-4inch/4.0inch_ESP32-4848S040.zip). The inspected mirror archive SHA-256 is `4f3f5761897c0899899bef3e547bd21b44addf7fa4f7ab69c0e9e8a38170637e`.

The demo uses ST7701 RGB565 with a 16 MHz pixel clock, type-1 panel initialization over three-wire SPI, and GT911 touch polled over I²C on SDA GPIO19 and SCL GPIO45, with both axes flipped and no touch interrupt/reset GPIO. Active-high backlight is GPIO38. The rest of the display bus and timings are isolated in [board.cpp](../firmware/src/board.cpp). These are the vendor demo's values for that profile. The board driver also applies the bundled Arduino_GFX changes to the upstream type-1 table. It sends a software reset, clears the MDT bit in register `0xCD`, waits 10 ms before sleep-out and sends display inversion off. Match these settings when checking colour. A rear daughterboard has its own separate evidence gate.

## Check both units before flashing

1. Photograph the whole rear PCB of each display square-on, with the USB edge identified. Add close-ups where the model and revision silkscreen, ESP32 module marking, LCD flex part number, touch flex marking and all rear connector labels are legible. Include the AliExpress order's selected variant. Keep the photograph of the connector oriented to the USB edge and show the pin-1 mark or keyed side.
2. Compare the exact revision, LCD and touch flex with the manufacturer pack. Request the corresponding schematic and demo if the markings differ or the flex cannot be identified. Record flash size, PSRAM type and the USB serial port. Back up factory flash with the matching flash size before replacing it.
3. Power the matching factory demo over USB first. Check colour order, orientation, stable refresh and all four corners. Only after identification, build the repository's `guition-panel-check` and flash it explicitly with `pio run -d firmware -e guition-panel-check -t upload --upload-port COMx`. Check the red, green and blue bars left to right, and tap all four corner buttons. The USB console at 115200 reports the GT911 product ID and a corner mask. All four corners give `0xF`. Then provision and flash `guition-4848s040`.
4. Boot with the rear connector empty. Check Board, Briefing, brightness and **Sensor not connected**. Check stable render and touch with Wi-Fi, TLS and BLE active. Record boot log, free and minimum internal heap, PSRAM use and response to bridge restarts.
5. Photograph the model/firmware screen or label of each Hue bulb and record BLE address type. Pair one bulb at a time using the [firmware instructions](../firmware/README.md). Check power and brightness readback, any white temperature control, and reconnect after separately power cycling bulb and display. Repeat with home internet disconnected and while the phone app is used.
6. Before connecting anything to the rear header, complete the measurements in the [BME688 brief](../hardware/bme688-breakout/README.md).

## First unit USB bring-up

On 8 December 2026, the photographed unit connected through its CH340 USB serial adapter. The loader reported ESP32-S3 revision v0.2 and 16 MiB of flash. A complete flash image was backed up and its size and SHA-256 were checked before uploading `guition-panel-check`. The upload verified each written region. The checker booted the 480 × 480 profile, reported 8 MiB-class PSRAM, and read GT911 product ID `911` at I²C address `0x5D`.

All four physical touch buttons registered. The serial checker reported corner mask 0xF. The full `guition-4848s040` firmware was then uploaded and booted over USB with the sensor absent. The initial LittleFS mount found an empty partition. The factory backup confirmed the app's filesystem range had been erased, so an empty LittleFS image was written only to that range and the subsequent boot passed without a mount error.

A USB diagnostic rendered a fixture JPEG on the panel and exercised all three appearance presets (Petal, Focus and Dark). The normal app was then uploaded and verified to boot. This check used a local image.

## Two-display commissioning

Both units joined the same home Wi-Fi for the paired test. Display B joined through the on-screen QR setup and used the remote TLS MQTT route. A note travelled in each direction and the receiving display marked it **Seen**. Both notes stayed pinned. Display B also downloaded the existing Discord photo, and the bridge persisted **Seen** from both displays. Signed firmware was installed over Wi-Fi and checked against the published image by USB readback. On B, the USB-C edge faced down and the Board and Connect tabs responded to touch.

The remaining deployment check is to commission Display B on the second home's Wi-Fi and exchange a fresh note.

## Local Hue Bluetooth

Display B paired with a Philips Hue **LCA001** running firmware **1.163.5**, using Bluetooth with no Hue Bridge. The bulb initially rejected a new bond. After an authorised reset, it paired and Display B subsequently restored the saved bond after its own reboot.

On 9 December 2026, the following checks passed on Display B:

| Check | Result |
| --- | --- |
| Control with Wi-Fi off | The operator switched the lamp off and back on and changed its brightness from Room. The USB log confirmed Wi-Fi was disabled and recorded brightness readbacks over Bluetooth. |
| Reconnect after the bulb lost power | Display B stayed powered with Wi-Fi off while the bulb was switched off at the wall and back on. The USB log recorded a fresh connection to the same model and firmware and subsequent brightness readbacks. The operator confirmed the Read preset worked. |
| Restore Wi-Fi | **Reconnect Wi-Fi** reused the saved network and restored the MQTT session. |

To repeat, use **Connect → Disconnect Wi-Fi** and wait for **Wi-Fi off**. Use the lamp controls in **Room**. Leave the display powered and switch only the bulb off at the wall for about 10 seconds. Switch it back on, wait for **Hue connected**, then adjust the lamp brightness before restoring Wi-Fi. The USB log reports the bulb model, a fresh connection after power returns, and the readback after a successful command.

## Rear connector and environmental sensor

The boards ran with the rear connector empty and showed **Sensor not connected**. Confirm the connector pin order, voltage, orientation and mounting before laying out the [BME688 breakout](../hardware/bme688-breakout/README.md).
