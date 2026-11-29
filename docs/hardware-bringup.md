# Hardware bring-up

These are acceptance checks to perform, **not completed test results**.

1. Identify both PCB revisions and obtain the matching schematic and vendor demonstration. Record supply requirements, processor/module, flash, PSRAM, LCD interface, touch controller and header pinout. Keep unsupported assignments unset.
2. Run the matching vendor display/touch demonstration. Check orientation, touch calibration, backlight control and stable refresh before changing its framework or driver versions.
3. Bring up the application with no sensor fitted. Confirm it reaches the message board and reports sensor absence without boot failure, retry loops or fabricated measurements.
4. Test local Hue pairing on the actual bulb using a minimal BLE client. Exercise supported controls, save bonding information and verify recovery after independent display/bulb restarts and use of the phone app.
5. Combine Wi-Fi messaging, BLE and display updates. Check UI responsiveness, reconnect behaviour, internal heap and PSRAM usage. Record versions and observed results.
6. Add and validate the future sensor breakout only after its electrical and mechanical design gates are satisfied.

Relevant references: [Espressif Wi-Fi/BLE coexistence](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/coexist.html), [ESP32-S3 Hue demonstration](https://github.com/MarcedForLife/hue-ble-presence-detector), [Hue BLE pairing guidance](https://www.home-assistant.io/integrations/hue_ble/).
