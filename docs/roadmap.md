# Implementation stages

| Stage | Current implementation | Next evidence |
| --- | --- | --- |
| Shared board | Python/SQLite, MQTT, two-window demo and end-to-end verification | Provision a TLS broker and two devices for daily use |
| Briefing | Collector-shape adapter, generation and failure fixtures, independent upstream exporter patch | Review the patch, then configure the two locations and refresh schedules |
| Display | LVGL Board, Briefing and Room, firmware cache/outbox, vendor-derived Guition profile and panel check | Confirm both PCB revisions and test the vendor display demo on hardware |
| Lighting | Local NimBLE driver and labelled simulator | Commission exact room bulbs and check readback, independent restarts and radio coexistence |
| Discord | Restricted guild command adapter and host checks | Register and test in the intended private channel |
| BME688 | Disabled sensor and rear-board design brief | Confirm the connector and enclosure measurements before layout |

See [deployment](deployment.md) and [hardware bring-up](hardware-bringup.md).
