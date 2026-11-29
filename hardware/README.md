# Hardware scope

**Status: planning documentation only.** The current hardware is the ESP32 display boards. No sensor breakout, schematic, PCB layout or tested firmware is supplied here.

| Item | Current position |
| --- | --- |
| Two ESP32-S3 displays | Advertised as 4-inch, 480 × 480, capacitive touch; USB/mains powered |
| Exact board revision | Unconfirmed; identify both boards before selecting drivers or assigning GPIOs |
| Hue bulbs | Existing room lights; model, Bluetooth support and pairing remain to be checked |
| BME688 breakout | Future custom board, intended to attach behind the display |

The [seller listing](https://a.aliexpress.com/_EvpHgPk) is not a verified schematic. A [Guition 4-inch ESP32-S3 module](https://www.guition.com/esp32-display-module/4-inch-esp32s3-display-module) is a possible family match, **not an approved board profile**.

Keep display timings, LCD/touch controllers, GPIOs, backlight polarity, flash/PSRAM configuration and connector assignments in a board profile backed by manufacturer documentation. Photograph both sides and record the PCB revision, rear-header orientation and measured dimensions.

Software development proceeds with the sensor disabled. See [bring-up](../docs/hardware-bringup.md) and the [future breakout requirements](bme688-breakout/README.md).
