# Codex build prompt: Together Display

You are working on **Together Display**, a personal embedded project for two people living in different locations. Build the software in this repository, working in small, reviewable stages. Start by reading `AGENTS.md`, `README.md`, the architecture and hardware documents, and any existing code or contracts. Treat the repository's current status accurately: a project brief or scaffold is not a working application.

## Product and hardware context

We have two USB-powered ESP32-S3 development boards advertised as 4.0-inch, 480 × 480, capacitive-touch displays with LVGL support. Each device will use its own home's Wi-Fi and control its own room's Hue bulb over Bluetooth. The exact display-board model, revision, schematic, display controller, touch controller, exposed connector voltages and available GPIOs are **not yet verified**. The seller link is a clue, not a pinout specification. Do not assume that a similarly named Guition board is identical.

The devices should provide a shared pinned message board, weather and TfL information, and local lighting controls. Later, we will design a custom BME688 breakout to connect at the back of each display. **We currently have no environmental sensor. The complete first release must operate without one.** Do not require a sensor purchase, soldering or finished PCB to develop or use the initial software.

We own the Python project at https://github.com/DionCroft/Discord-Debrief and can develop an integration with it. Its inspected design is a scheduled data collector and Discord report sender that exits after running. It is not currently an always-connected Discord command listener. Reinspect the current repository before relying on function names or behaviour; record the inspected commit. Keep this new project independent and prepare any changes to Discord-Debrief as a separate, reviewable integration proposal or patch.

## First release

Implement these functions with an explicit distinction between implemented software, simulated devices and physically verified hardware:

1. **Shared board:** both people can create a short note, pin it, acknowledge it and remove or archive it. Support a small touch keyboard and configurable quick replies. A note remains pinned when marked seen. Track seen state separately for each person, and distinguish a queued note, a server-accepted note and a person having seen it. Give notes stable IDs, author identity, timestamps and revisions. Document character and UTF-8 byte limits.
2. **Briefing:** show concise weather and TfL cards with source timestamps, fetch status and age. Configure weather location and relevant TfL lines per device. Preserve the distinction between disruption status and departures: do not label line-status data as live train arrival information. An empty or failed response must not become an “all good” status.
3. **Room and lighting:** offer power and brightness controls, plus white temperature or colour only where the selected Hue bulb supports them. Keep local light control independent of the internet service. Display connected, reconnecting and unavailable states honestly.
4. **Future environment:** show “Sensor not connected” when no sensor is configured or detected. Missing readings are unavailable values, never zero or invented plausible measurements. Sensor absence must not interrupt startup, messaging, briefing or lighting.

Use a clear, touch-friendly 480 × 480 layout with large controls, readable text, restrained animations and adjustable screen brightness. Show the person's name and local connection state without technical clutter. Establish the supported font and character coverage, including what happens to unsupported emoji. Keep demonstration data visibly marked and isolated from normal operation. A web mockup alone does not satisfy this embedded project.

## Architecture and ownership of state

Use C++ firmware with LVGL and a supported ESP32 BLE stack, preferably NimBLE. Select one build system and dependency set after checking the actual board's vendor example. ESP-IDF or a suitable PlatformIO/Arduino configuration is acceptable; explain the choice. Pin compatible versions. Do not combine unrelated LVGL 8 and LVGL 9 examples or guess display timings.

Use a small persistent Python bridge service with SQLite as the **canonical shared-board state**. Discord and the displays are clients of that service. Prefer MQTT over TLS for device communication unless an equally simple alternative has a clear benefit. Keep data models, transport, persistence, Discord adapters, board-specific hardware and UI separable without building a general-purpose framework.

The existing debrief job and the new persistent bridge have different lifecycles. Document how each runs and how the collector hands structured data to the bridge. Avoid introducing Kubernetes, multiple databases or a large web frontend for a two-device application.

Native Discord pins are optional later integration work. They are not the MVP's source of truth. If implemented, translate Discord pin/unpin/delete actions into the same board commands, retain ID mappings, reconcile after reconnect and document conflicts. A missing event or failed Discord fetch must not erase the canonical board.

## Contracts, reconnects and offline behaviour

Define versioned, bounded messages and examples for board snapshots, commands, acknowledgements, briefing data, device presence and optional environment readings. Align implementation with any contracts already present. Give each command an idempotency key and bind the authenticated client to its permitted device/person identity; do not trust a payload's arbitrary author field.

Use retained MQTT messages for appropriate latest-state snapshots, not as chat history. Do not retain one-shot commands or replay old lighting actions on reconnect. Assume duplicate delivery is possible. Deduplicate commands, apply revisions consistently and acknowledge persisted results. Store note history and seen state in SQLite with clear retention limits.

Cache the last confirmed board and briefing on each device using bounded storage. Show stale data with its age. Use a bounded queue for offline note operations and reconcile them after reconnect without duplicate notes or silent loss. Define conflict handling for a stale edit or deletion. Rate-limit persistent writes so a slider or frequent refresh cannot continually rewrite flash.

Network requests, reconnects and BLE discovery must not block the UI. Use timeouts, backoff, bounded queues and recovery states. Preserve useful local functions when the bridge, Wi-Fi, a source API or the lamp is unavailable. Store timestamps in UTC and render them using configurable local time; document behaviour before the clock is synchronized.

Use separate credentials and broker permissions for each device and a separate service identity. Verify TLS certificates and provide a practical provisioning path. Keep Discord credentials, provider secrets, Wi-Fi credentials and pairing material out of committed files and logs. Supply `.env.example` and configuration examples with placeholders only. A local development broker may use a clearly restricted development configuration; never present it as a public deployment configuration.

## Discord and debrief integration

Inspect Discord-Debrief's collector and formatter separately. Prefer a compact JSON adapter built from its structured weather/TfL data, before Discord text or embed formatting. Do not scrape our own reports back out of Discord when we already own the source data. Preserve source availability, observation time, fetch time and units instead of passing a large formatted report to an ESP32.

Implement and test the adapter against representative collector output. Keep Discord report delivery and device-feed delivery independent: a failure in either should be observable without suppressing the other. Preserve the existing report schedule; device refresh rates should be configurable and appropriate for each data source, not automatically tied to every full Discord debrief.

For interactive notes, provide a small Discord adapter to the persistent board service. Prefer explicit commands and a configured private channel. Verify current Discord API, intent and permission requirements from official documentation. Use least-privilege access, avoid message echo loops and document command registration. Do not assume the existing scheduled notifier can receive events or that posting slash-command text invokes a command.

Implement dry-run or local test modes so development needs no live Discord messages. Do not deploy services, send messages to real channels, modify the existing Discord-Debrief repository or create external subscriptions without the user's authorization for those actions.

## Local Hue Bluetooth implementation

Use one local bulb per display initially. Exact bulb models, Bluetooth support and firmware are unknown. Hue Bluetooth control has community implementations; do not describe it as an officially supported public Hue BLE API. Reuse compatible code only after checking its licence, target platform, dependency versions and actual scope.

Provide a lighting interface with explicit set-power, set-brightness and supported colour operations, availability and state feedback. Keep a clearly labelled simulated driver for development. Add the real BLE driver as a separate stage: discovery, commissioning, pairing/bonding, persistent bond storage, capability detection, commands, readback or notifications, and recovery after independent restarts. Do not claim an arbitrary bulb is compatible from its Hue branding alone.

Coalesce slider updates, bound retries and keep connection work outside LVGL callbacks. Test coexistence with Wi-Fi and the user's Hue app. Do not factory-reset a bulb automatically. Offer a documented re-pairing path if a reset or changed identity makes the old bond unusable. A Hue Bridge HTTPS adapter can be a later alternative if the user has a Bridge; it is not a required purchase.

## BME688 and the future rear breakout

Define a sensor interface now and disable the physical sensor driver by default. The normal build must work with no BME688 and no BSEC dependency. Keep any simulated measurements explicitly in demo mode. Later, add hardware detection and readings through the same interface without redesigning the rest of the application.

For now, prepare a hardware design brief and verification checklist, not fabricated manufacturing files. Before selecting the connector, GPIO mapping, mounting holes or PCB outline, obtain the actual board schematic, rear photographs, connector measurements and available enclosure space. Verify which exposed pins are occupied by display, touch, storage, audio or boot functions and whether a labelled power pin is 5 V or 3.3 V.

Follow the current Bosch BME688 reference circuit and handling guidance for supply and I/O levels, decoupling, I²C pull-ups and address selection. Do not apply 5 V to the bare sensor. A rear-mounted board needs ventilation, thermal separation from the display and regulator, and respect for the ESP32 antenna clearance. Mechanical fit alone is insufficient for representative room measurements.

Label temperature, humidity, pressure and gas-derived estimates accurately. Do not present the BME688 as a direct CO₂, particulate or pollen sensor. Evaluate Bosch algorithm support, licensing and saved calibration state when that later stage is authorized; avoid making it a prerequisite for the first release. Keep indoor sensor estimates distinct from outdoor API air-quality information.

## Implementation sequence

**Stage 1 — working software core.** Inspect the repository, resolve routine choices and implement the canonical board service, SQLite persistence, versioned contracts and MQTT transport. Provide two simulated clients representing the two homes and demonstrate create, seen, archive, restart and reconnect. Defer note editing until its conflict policy is specified. Deliver executable code with exact setup and test commands, not only an architecture description.

**Stage 2 — briefing adapter.** Implement the debrief adapter and representative fixture-based tests, including unavailable and stale source data. Provide the structured collector handoff as a separately reviewable integration proposal without changing the existing report behaviour.

**Stage 3 — display integration.** Add the firmware application, UI, bounded caches and service clients around a board abstraction. Obtain or verify the board profile and reproduce its vendor display/touch example before integrating it. If identifying information is missing, complete the portable parts and state exactly which physical configuration remains blocked. Never invent a pinout to make a build appear finished. Keep sensor-disabled operation as the normal configuration.

**Stage 4 — Hue Bluetooth.** Prove pairing and basic control on the real bulb before presenting its UI controls as hardware verified. Integrate the driver and verify coexistence, saved bonds and recovery. A small early pairing experiment may run in parallel with earlier software work once hardware is accessible.

**Stage 5 — live Discord and daily use.** Add and validate the Discord command adapter and real collector handoff, with authorization for live operations. Provide clear configuration, deployment and recovery instructions. Do not let a missing credential block completed local development.

**Stage 6 — later sensor hardware.** Develop the breakout only after the mechanical and electrical evidence exists. Bring up the sensor independently, assess thermal bias in its actual rear position, and then enable it through the existing interface. Leave this stage documented and deferred while no sensor is available.

## Validation and delivery

Write meaningful tests for persistent per-person seen state, duplicate commands, bounded offline queues, restart/reconnect recovery, stale or unavailable feeds, malformed/oversized payloads, identity restrictions and sensor-absent startup. Test adapter behaviour when one delivery destination fails. Separate host tests, cross-compilation and physical testing; success in one is not evidence for the others. Do not add tests that only restate implementation details.

Provide concise run instructions, configuration examples, dependency versions, a deployment example, troubleshooting notes and a hardware verification checklist. Use small commits and preserve unrelated work. Initialize a repository if needed; if creating a remote is available and authorized, default to a private `together-display` repository. Never claim a remote, deployment, compile, flash or hardware test succeeded without verifying it.

Make progress on all unblocked work before asking questions. At each handoff, report what runs, exact verification commands and results, what is simulated, and the remaining hardware or credential requirements. Finish with the next concrete action needed to run the result on the two physical displays.

## Starting references

- Existing collector: https://github.com/DionCroft/Discord-Debrief
- Ordered display listing, exact variant unverified: https://a.aliexpress.com/_EvpHgPk
- ESP32-S3 BLE stack: https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/ble/overview.html
- ESP32-S3 radio coexistence: https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/coexist.html
- Hue BLE S3 precedent: https://github.com/MarcedForLife/hue-ble-presence-detector
- Hue BLE protocol reference, Python implementation: https://github.com/flip-dots/HueBLE
- Discord developer documentation: https://docs.discord.com/developers/intro
- Bosch BME688 datasheet: https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme688-ds000.pdf

Verify current documentation before implementation; these references are starting points, not guarantees of board or bulb compatibility.
