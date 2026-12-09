# Architecture

The bridge owns the shared board and persists it in SQLite. Both displays and the optional Discord adapter are clients. Display Wi-Fi sessions are outbound MQTT connections. Hue BLE and the optional environment interface are local to each display.

```mermaid
flowchart LR
    A[Display A] <-->|TLS MQTT| M[MQTT broker]
    B[Display B] <-->|TLS MQTT| M
    M <-->|Commands and snapshots| P[Python bridge]
    P <-->|Board state and receipts| S[(SQLite)]
    D[Optional Discord commands] --> P
    W[Weather and TfL sources] --> P
    A <-->|Local Bluetooth| L1[Hue bulb A]
    B <-->|Local Bluetooth| L2[Hue bulb B]
```

| Component | Responsibility |
| --- | --- |
| Python bridge | Authenticate scope through provisioned MQTT topics, apply canonical board commands, publish snapshots and ingest briefing sources |
| SQLite | Notes, per-person Seen timestamps, archive history, revisions and request receipts |
| MQTT broker | Retained snapshots, last wills and QoS 1 delivery |
| ESP32 | LVGL UI, stored cache and request outbox, local Hue BLE and optional environment |
| Discord-Debrief | Structured weather/TfL collection and its existing scheduled reports |

## Board and reconnects

SQLite commits the mutation and its request receipt before MQTT results are published. A startup or reconnect reads the current snapshot from SQLite. Stable request IDs resolve ambiguous deliveries. A Seen acknowledgement records a person without archiving the note. The author can explicitly archive against the current revision. See the [transport contract](protocol.md).

## Firmware

A single Arduino application task owns all LVGL calls. ESP-MQTT has its own worker and passes bounded messages through a queue. NimBLE blocking scans, bonding and GATT operations run in a dedicated task. The board-specific driver sits under the portable UI. Boot does not require Wi-Fi, time, a lamp, or any environmental hardware. Wi-Fi and TLS use their own retry paths, while the bulb uses independent backoff. Unconfirmed data and missing hardware have explicit UI states.

## External integrations

The [briefing adapter](discord-integration.md) reads structured data before Discord formatting. The bridge can also fetch Open-Meteo and TfL directly in background workers and store the last successful source readings in SQLite. Each provider uses its own fetch and observation time and expiry. The optional live Discord adapter applies the same board commands and restricts them to the configured guild, channel and users. A Discord registration failure leaves the MQTT service running. Native Discord pins remain outside the initial release.
