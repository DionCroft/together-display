# Future BME688 breakout

Both first-release displays boot without this board and show **Sensor not connected**. This brief is a design gate for a later rear-mounted daughterboard.

## Measurements before layout

| Item | Evidence to record for both displays |
| --- | --- |
| Source revision | PCB silkscreen and revision, ESP32/module markings and matching manufacturer schematic. |
| Pin order and orientation | Number the header positions from the moulded pin-1 or keyed end. Take a square-on rear picture with the USB edge visible. Annotate the mating connector's face and cable direction. Verify every pin-to-net assignment with the schematic and continuity checks on an unpowered board. |
| Power | Check ground continuity unpowered. Measure supply and idle logic levels against confirmed ground on USB power, including with the screen at full brightness. Record whether 5 V or 3.3 V is present, regulator current budget and spare current after the display and radios. |
| GPIO and I²C | Determine which pins are available after RGB, panel initialization, GT911, SD, UART, audio, USB, PSRAM and boot strapping. Verify any existing I²C pull-ups and voltage, bus capacitance, address conflicts and resulting rise time before considering a shared bus. |
| Mechanical | Measure connector pitch, connector height and insertion clearance, hole centre distances, screws and standoff height, enclosure wall depth and airflow opening. Use the USB edge as a reference. Include clearances to the LCD flex, switches, cable bend and ESP32 antenna keep-out. |

Leave supply, pin assignments and board dimensions blank until both revisions and the selected connector are verified. A vendor display pin configuration does not establish the rear header pinout.

## Electrical and placement requirements

Follow Bosch BME688 datasheet revision 1.3, including its I²C reference circuit. Use verified 3.3 V for VDD and VDDIO with the specified local decoupling. If the header supplies 5 V, use appropriate regulation and keep the sensor supply and I/O within Bosch limits. Tie CSB according to the I²C diagram and strap SDO to select `0x76` or `0x77`. Choose bus pull-ups for the verified bus and account for any existing ones. Document grounding, connector orientation and strain relief before layout.

Place the sensor at a ventilated edge with room around the port and separation from the warm display, backlight, ESP32 and regulator. Use enclosure vents and consider a projecting sensor section or short cable if the rear area is warm. Keep copper and the daughterboard clear of the ESP32 antenna region. Follow Bosch handling and contamination guidance, including protection from flux, solvents and enclosure off-gassing. Validate readings against an independent reference with the screen dim and bright after thermal stabilization.

Represent absent, disabled, warming-up, stale and failed readings separately. Report measured temperature, humidity, pressure and gas resistance with units. Any gas-derived index requires its algorithm, calibration state and validity. The BME688 does not directly measure CO₂ or particulates. Evaluate BSEC and its licensing when the sensor is added.

[Bosch BME688 datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme688-ds000.pdf) · [Bosch mounting and handling guidance](https://www.bosch-sensortec.com/media/boschsensortec/downloads/handling_soldering_mounting_instructions/bst-bme680-hs000.pdf)
