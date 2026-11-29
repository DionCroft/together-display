# Transport and data contract proposal

This is a starting specification for Codex to implement and refine with executable schemas. The examples are documentation fixtures, not a live protocol implementation.

## Topics and ownership

Use a versioned prefix and provisioned IDs. For example, `together/v1`:

| Topic suffix | Publisher → subscriber | Retain / QoS |
| --- | --- | --- |
| `boards/{board_id}/snapshot` | Bridge → authorized devices | Retain / 1 |
| `devices/{device_id}/requests` | Device → bridge | No retain / 1 |
| `devices/{device_id}/results` | Bridge → device | No retain / 1 |
| `feeds/{location_id}/snapshot` | Bridge → relevant devices | Retain / 1 |
| `devices/{device_id}/availability` | Device / broker last will → bridge | Retain / 1 |
| `devices/{device_id}/commands` | Bridge → device, optional remote lighting | No retain / 1 |

The bridge alone publishes authoritative board/feed snapshots. Give each device the minimum topics it needs through broker ACLs. Derive the requesting principal from the provisioned device topic/credentials, not an arbitrary identity in the message body. QoS 1 permits duplicates; application processing must be idempotent.

## Notes and requests

Start with `note.create`, `note.seen` and `note.archive`. Each request carries `schema_version`, a stable `request_id`, `device_id`, `board_id`, `operation`, and operation-specific data. A client-generated note ID may be used for an offline create if the bridge validates its uniqueness and ownership. Confirm this choice in the executable contract.

The server returns the same logical result for a duplicate request. Persist deduplication and the accepted change atomically. A result includes the request ID, accepted/rejected status, canonical note ID when relevant, and an error code or accepted board revision. A transport acknowledgement is not an application acceptance.

A board snapshot includes a monotonic revision and stable note IDs. It records each participant's Seen timestamp separately. An old snapshot cannot undo a newer accepted state. Define archive/tombstone and outbox-retention rules together so delayed retries cannot bring old notes back.

Proposed initial limits: 12 active notes, 160 Unicode code points and 640 UTF-8 bytes per note, and a 16 KiB maximum serialized board snapshot. Validate actual serialized size as well as per-field limits; return a clear full-board/too-large error instead of silent loss. Revisit these limits after measuring the verified display configuration. Unsupported glyphs need a documented fallback.

Use UTC RFC 3339 timestamps for storage/transport, and the configured IANA timezone for display. A device with an unsynchronized clock must not create apparently authoritative server timestamps.

## Briefing state

Every source has its own status (`ok`, `stale`, `unavailable`), `fetched_at`, optional `observed_at`, and explicit units. Keep weather and TfL freshness separate. A stale cached value may be shown with its age; an unavailable value has a null reading and an explanatory state. Do not refresh the data's age just because it was republished from cache.

TfL line-status data is distinct from departure predictions. An empty or failed API response is not evidence of good service. Preserve the reason and appropriate source timestamp when available, bounded to the display's message budget.

## Local hardware

Hue control from the touchscreen is local and does not require an MQTT round trip. Maintain desired and confirmed state separately while a command is in flight. Show unavailable when disconnected and use feedback where supported. Remote Hue commands, if added, need unique command IDs, a bounded validity interval and duplicate suppression. Do not retain actuation commands or replay an expired command on reconnect.

Environment states include `disabled`, `not_connected`, `warming_up`, `ok`, `stale` and `error`. Numeric values are null until valid. The absence of a sensor is a normal operating condition, not a fatal boot error. Any simulated values must be explicitly labelled and excluded from production telemetry by default.

## Required behaviour checks

Verify a note sent by device A reaches B; Seen remains participant-specific; state survives a bridge restart; a duplicate create does not create a second note; an offline request converges after reconnect; archive is not undone by a delayed retry; stale source data stays visibly stale; and missing hardware does not prevent the rest of the application from operating.
