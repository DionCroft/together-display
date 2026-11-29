# Together Display

Two small touch displays for a shared message board, useful daily information, and local room controls.

**Status: project brief and repository starter.** The application, ESP32 firmware, live Discord connection, Hue driver and sensor PCB have not been implemented or hardware-tested. Example payloads are illustrative. Start implementation with [CODEX_PROMPT.md](CODEX_PROMPT.md).

## What we are building

One USB-powered ESP32-S3 display lives in each of two different homes. Both show the same pinned notes, with per-person Seen acknowledgements. A briefing view shows weather and selected TfL information. Each display controls its own nearby Bluetooth-capable Hue bulb. A custom BME688 daughterboard will later provide local environmental readings.

| Capability | Initial scope |
| --- | --- |
| Shared board | Create, view, acknowledge and archive short notes; quick replies; persistent shared state |
| Briefing | Compact weather/TfL data from the existing Discord-Debrief project; source age and unavailable states |
| Local lighting | Hue BLE pairing and local control, subject to exact bulb compatibility testing |
| Environment | Sensor interface and an honest `Sensor not connected` state; real sensor support later |
| Display | 4-inch, 480 × 480 capacitive touch; exact board revision and pinout still unverified |

The BME688 is **not currently present**. No sensor purchase, PCB manufacture or physical connection is required to begin software development.

## Proposed architecture

The persistent Python bridge and SQLite database own the shared board. Displays communicate through MQTT; use TLS and authentication for connections across the internet. The bridge also provides the Discord interface and consumes structured debrief data. Each ESP32 owns its local Hue BLE connection and, later, its I²C sensor. Local lighting and sensor functions should remain usable when the internet is unavailable.

The existing [DionCroft/Discord-Debrief](https://github.com/DionCroft/Discord-Debrief) repository remains a separate integration dependency. Its inspected collector already returns structured data, but its scheduled report script is not an always-running command listener. The new bridge fills that role.

See [architecture](docs/architecture.md), [protocol](docs/protocol.md), [Discord integration](docs/discord-integration.md) and the [roadmap](docs/roadmap.md).

## Start with Codex

Give Codex this repository and the complete contents of [CODEX_PROMPT.md](CODEX_PROMPT.md). It should read [AGENTS.md](AGENTS.md), inspect the starter, and implement the first executable milestone: the durable shared-board service, versioned protocol and two simulated device clients.

Physical display work starts from a confirmed vendor demo. Do not select GPIOs from a similar-looking board. Hardware uncertainty should delay only the hardware-dependent work, not the service, protocol or simulations.

## Repository map

| Path | Purpose |
| --- | --- |
| `CODEX_PROMPT.md` | Complete implementation request |
| `AGENTS.md` | Project rules for coding agents |
| `docs/` | Architecture, transport, integration and bring-up guidance |
| `firmware/` | ESP32 firmware boundary; implementation to be added |
| `services/` | Persistent bridge and debrief adapter boundary |
| `contracts/` | Location for executable schemas and contract fixtures |
| `examples/` | Clearly labelled configuration and payload examples |
| `hardware/` | Board evidence and future BME688 breakout requirements |
| `tools/` | Location for simulators and development tools |

## Unknowns to resolve when relevant

- Exact display board/model revision, schematic, exposed GPIOs, header supply voltage and manufacturer example.
- Hue bulb models/firmware and whether either home already has a Hue Bridge.
- An always-on host for the bridge and broker; each home does not need a separate server.
- Per-location weather coordinates and preferred TfL lines, supplied through private configuration.
- Rear mounting dimensions, connector and thermally suitable sensor position.

## Validation status

Only the starter documents, example JSON and repository consistency have been checked. No firmware compilation, network integration test, flashing, Bluetooth pairing or electrical measurement is claimed. Implementation must record its actual commands and results and maintain a separate list of physical checks.

No open-source licence has been selected. Choose one before public distribution, and retain all third-party attribution and licence obligations.
