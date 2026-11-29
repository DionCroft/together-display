# Implementation stages

All stages are pending. Documentation in this repository is not evidence that any stage has passed.

## 1. Durable message board without physical dependencies

Implement executable contracts, a persistent Python/SQLite bridge, authenticated local development transport, and two simulated devices. Demonstrate create, per-person Seen, archive, duplicate suppression, restart persistence and reconnect convergence. Supply exact run commands. The simulator must exercise the transport used by devices, not a second disconnected state model.

## 2. Briefing adapter

Normalize structured Discord-Debrief output with per-source freshness, errors and explicit units. Use labelled fixtures first. Provide the integration seam or a small separately reviewable patch for the existing repository. Keep Discord report generation and display delivery independently recoverable.

## 3. Confirmed display baseline

Identify the actual board and obtain its schematic/pinout/demo. Build and record the vendor display/touch baseline before changing its framework/LVGL combination. Add Board, Briefing and Room views, bounded cache/outbox storage, network recovery and optional-hardware states. Keep platform-neutral code testable while this evidence is missing.

## 4. Hue Bluetooth proof and integration

Run an early, small pairing/control experiment on the exact bulb. Confirm persistent bonds, supported controls, feedback, independent power-cycle recovery and operation alongside the Hue app. Integrate it into the UI with Wi-Fi/TLS/display load active. Record the bulb model, firmware and tested stack. A simulated driver is not completion of this stage.

## 5. Real Discord interaction and daily use

Add the authorized Discord interface to the same board service, with no second canonical state. Test synchronization, failures, reconnection and participant identity. Add optional native pin import/mirroring or remote lighting only after core behaviour is dependable. Document provisioning and backup/recovery.

## 6. Future BME688 breakout

Verify electrical/mechanical constraints, then design and review the rear daughterboard. Bring up real I²C readings with the display and Hue active. Assess placement bias before presenting readings as room measurements. Add gas/IAQ algorithms only with their calibration/validity states and applicable licensing understood.

## Definition of a useful initial delivery

A new checkout can run the service and two simulated devices from documented commands. It shows shared state surviving a restart, honest stale/unavailable feeds, and explicit absent hardware. Each subsequent delivery states what was host-tested, compiled and physically verified. Unknown pins and bulb models are recorded rather than guessed.
