# Source references

These are implementation references, not confirmation that the ordered board or bulbs match a particular example. Recheck current documentation when implementing.

## Existing project and hardware listing

- [Discord-Debrief](https://github.com/DionCroft/Discord-Debrief) — user's separate source/reporting project.
- [Ordered display listing supplied by the user](https://a.aliexpress.com/_EvpHgPk) — exact manufacturer/model/pinout not yet verified.
- [Bosch BME688 flyer supplied by the user](https://www.mouser.co.uk/datasheet/3/1046/1/bst-bme688-fl000.pdf).

## ESP32 and display

- [Espressif ESP32-S3](https://www.espressif.com/products/socs/esp32-s3).
- [ESP32-S3 Wi-Fi/BLE coexistence](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/coexist.html).
- [ESP32-S3 BLE architecture and NimBLE](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/ble/overview.html).
- [Espressif RGB LCD driver](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/lcd/rgb_lcd.html).
- [LVGL documentation](https://docs.lvgl.io/) — select documentation for the actual chosen major version.
- [ESP-MQTT](https://docs.espressif.com/projects/esp-mqtt/en/latest/esp32/).

## Hue

- [Philips Hue Bluetooth setup](https://www.philips-hue.com/en-us/explore-hue/faq/controls/how-to-connect-philips-hue-without-a-bridge) — Bluetooth-capable model identification and consumer setup.
- [TinyS3 Hue BLE example](https://github.com/MarcedForLife/hue-ble-presence-detector) — community on/off precedent on ESP32-S3, not universal compatibility.
- [HueBLE](https://github.com/flip-dots/HueBLE) — Python community protocol reference, not an Arduino drop-in.
- [Home Assistant Hue BLE](https://www.home-assistant.io/integrations/hue_ble/) — tested models and pairing/reconnection limitations of that integration.
- [Hue developer support](https://developers.meethue.com/explore/support/) and [API v2](https://developers.meethue.com/new-hue-api/) — documented local Bridge API; use HTTPS.

## Sensor

- [Bosch BME688 datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme688-ds000.pdf).
- [Bosch environmental sensor handling guidance](https://www.bosch-sensortec.com/media/boschsensortec/downloads/handling_soldering_mounting_instructions/bst-bme680-hs000.pdf) — confirm applicable BME6xy guidance for the selected part.
- [Bosch BSEC2 Arduino library](https://github.com/boschsensortec/Bosch-BSEC2-Library) — optional future algorithm integration; verify current target and licensing requirements.

## Discord and MQTT

- [Discord developer documentation](https://docs.discord.com/developers/intro).
- [Discord Gateway](https://docs.discord.com/developers/events/gateway).
- [Discord message/pin resources](https://docs.discord.com/developers/resources/message).
- [MQTT 3.1.1 specification](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html) — QoS duplicates, retained messages and last-will semantics.
