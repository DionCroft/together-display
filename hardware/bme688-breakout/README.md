# Future BME688 breakout

**Planned hardware; no fabrication-ready design exists.** The first release must operate without this sensor. Show “Sensor not connected” when appropriate; reserve simulated readings for an explicitly labelled demo mode.

## Electrical design gates

- Confirm the actual rear header, supply voltage, available current and occupied GPIOs from the board schematic and measurements. Display, touch, memory or optional peripherals may already use exposed signals.
- Use a verified 3.3 V supply and 3.3 V I²C signalling for the bare sensor. If the chosen header supplies 5 V, provide appropriate regulation; never connect 5 V directly to the BME688 or assume its I/O is tolerant.
- Follow Bosch's current reference circuit for VDD/VDDIO, grounding, local decoupling and CSB configuration. In I²C mode, tie CSB as specified; strap SDO deliberately for address `0x76` or `0x77`, without leaving it floating.
- Size pull-ups for the complete bus, accounting for any already fitted. Verify bus sharing, connector orientation and labelled power/data pins before layout.

## Mechanical and measurement requirements

Measure mounting holes, standoffs, connector height and enclosure clearance before choosing the PCB outline. Keep the sensor ventilated and thermally separated from the display, regulator and ESP32; consider a projecting section, thermal slots or a short cable. Respect the display module's antenna keep-out. Follow Bosch's soldering, handling and contamination guidance.

A constant temperature offset does not establish valid humidity or gas measurements. Validate placement against an independent reference with the display at different brightness levels and after warm-up.

BME688 provides temperature, humidity, pressure and a gas response. IAQ/eCO₂ outputs require processing and suitable interpretation; it does not directly measure CO₂ or particulate matter. Evaluate BSEC target support, licence and state persistence when adding that software.

References: [Bosch product information](https://www.bosch-sensortec.com/en/products/environmental-sensors/gas-sensors/bme688), [full datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme688-ds000.pdf), [handling guidance](https://www.bosch-sensortec.com/media/boschsensortec/downloads/handling_soldering_mounting_instructions/bst-bme680-hs000.pdf), [Bosch BSEC2 library](https://github.com/boschsensortec/Bosch-BSEC2-Library).
