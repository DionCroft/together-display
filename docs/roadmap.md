# Project status

| Area | Current evidence | Next hardware check |
| --- | --- | --- |
| Shared board | Two physical displays exchanged pinned notes and recorded Seen. The simulator also checks duplicate requests, bridge restarts and offline delivery. | Repeat from the second home’s Wi-Fi. |
| Briefing | The demo and bridge can use live Open-Meteo/TfL data or structured Discord-Debrief feeds. Fixtures cover stale and unavailable sources. | Configure the weather location and saved commute for each home. |
| Display and updates | Both Guition displays ran the application. Display B passed the USB-C-down touch check and installed signed OTA firmware over Wi-Fi. | Verify any different panel or PCB revision before flashing. |
| Discord | A live Discord photo reached the shared board and both displays recorded Seen. | Configure separate Discord permissions for a new deployment. |
| Lighting | Display B bonded with a Hue LCA001. The [hardware record](hardware-bringup.md#local-hue-bluetooth) lists the checks that passed. | Repeat commissioning with the bulb at the second home. |
| BME688 breakout | Firmware boots with the sensor disabled. The rear board has a [design brief](../hardware/bme688-breakout/README.md). | Verify connector and enclosure measurements before layout. |
