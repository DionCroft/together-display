# Architecture proposal

This document specifies intended behaviour. None of these services or drivers is implemented in the starter.

## Responsibilities

| Component | Responsibility |
| --- | --- |
| Persistent Python bridge | Validate board commands, persist notes/acknowledgements, publish snapshots, expose the Discord interface and ingest compact feed data |
| SQLite | Canonical notes, per-person Seen state, command deduplication, source snapshots and optional Discord message mappings |
| MQTT broker | Authenticated transport, retained current snapshots and device availability; not durable note history |
| ESP32 A / ESP32 B | Touch UI, local cache/outbox, MQTT client, local Hue BLE control and optional future sensor driver |
| Existing debrief collector | Source weather/TfL data and its existing reports; separate from the persistent bridge |

All devices initiate outbound connections. Do not require inbound port forwarding at either home. A managed broker or a correctly administered server is suitable; production hosting is not part of this starter. An unauthenticated development broker, if supplied later, must bind only to loopback by default.

## Board semantics

The bridge database is authoritative. The same command handling path accepts display and Discord actions. A successful update commits the database transaction before publishing the new snapshot. Re-publish from the database on restart/reconnect, rather than relying on the broker's retained data to reconstruct history.

Notes have stable IDs, author identity, content, timestamps, per-person Seen state and an archive status. An acknowledgement records that one participant has seen a note; it does not archive or delete the note. Start with create, acknowledge and archive. Add text editing only with an explicit conflict policy.

Generate stable request IDs before enqueueing an offline action. Deduplicate repeated requests within their authenticated device/user scope. Maintain an outbox and retry with backoff. Render pending notes distinctly until the server accepts them. The server must not resurrect an archived note because a late client resends an older copy.

Author identity is derived from a provisioned device or authenticated Discord user. A device should not be able to claim the other participant merely by changing a payload field. Device identity and participant identity are separate so a replacement display can retain a person's acknowledgement history.

## Firmware boundaries

Use separate UI, board-support, shared-board transport, lighting and environment modules. Pick the toolchain and LVGL major version from the confirmed vendor baseline. Do not run a blocking Bluetooth scan, TLS reconnect or sensor initialization inside an LVGL event callback.

Place bulky display buffers in suitable memory when the verified module supports it; also measure internal heap with display refresh, Wi-Fi, TLS and BLE active together. External PSRAM capacity does not prove that internal allocations and DMA requirements are satisfied.

The UI should provide Board, Briefing and Room views. Room contains lighting and the optional environment section. Configure a useful default brightness and night dimming. A screen dimming policy must not silently change the bulb's brightness.

Use local cache age indicators when disconnected. Local Hue controls and later sensor readings should remain independent of bridge/internet availability. Recover without a reset when practical. A lamp switched off at its power supply is unavailable, not a confirmed BLE-off state.

## Source data and Discord

Normalize the debrief collector's structured output into compact versioned payloads. Keep collection, Discord formatting and display publishing separate so one output failure does not prevent the other output from being attempted. Record source timestamps only when supplied; otherwise retain an explicitly labelled fetch time. Never turn a missing TfL result into an all-clear message.

Locations and selected transport lines are per-device configuration. The existing collector uses a London location; support for arbitrary locations must be implemented rather than assumed.

Discord is an interface to the board service. Begin with a controlled channel or explicit application commands. Native Discord pins can be imported or mirrored later with stable mappings, idempotent updates and an explicit reconciliation policy.

## Future hardware

The environment module initially reports `not_connected` or `disabled`. A custom BME688 breakout is a later hardware milestone. Preserve the interface and UI states now; implement actual acquisition only after the board header, supply, GPIO availability and mechanical arrangement are verified.
