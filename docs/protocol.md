# Transport and data contract

All topics start with `together/v1`. Application messages carry `schema_version: 1`. ID fields used in topics are 1–32 lowercase ASCII letters, digits and hyphens, beginning with a letter or digit. MQTT 3.1.1 is used at QoS 1. The broker ACL binds credentials to topic permissions.

| Suffix | Publisher | Retained |
| --- | --- | --- |
| `boards/{board_id}/snapshot` | Bridge | Yes |
| `boards/{board_id}/availability` | Bridge or broker last will | Yes |
| `devices/{device_id}/requests` | Provisioned device | No |
| `devices/{device_id}/results` | Bridge | No |
| `devices/{device_id}/availability` | Provisioned device or broker last will | Yes |
| `feeds/{location_id}/snapshot` | Bridge | Yes |

A request carries `device_id`, `board_id`, a canonical UUIDv4 `request_id` and `operation`. `note.create` adds `body`, `note.seen` adds `note_id` and `note.archive` adds `note_id` and `expected_revision`. Unknown request fields are rejected. The bridge derives participant ID from the MQTT topic and its provisioning map. The Discord adapter derives it from a restricted guild interaction. MQTT transport acknowledgement does not signify acceptance.

A result reports `status`, its `request_id` and either an error code or the committed `note_id` and `board_revision`. Version 1 has up to 12 pinned notes, 160 Unicode code points and 640 UTF-8 bytes of printable plain text per body, with optional newlines. Requests cap at 2 KiB and board snapshots at 16 KiB. Snapshots include `generated_at` (last board change), a monotonic board revision and a current note list. Each note has an immutable ID, author, creation time, revision and a separate Seen timestamp for each participant. All persisted and transmitted timestamps are UTC. An archived note disappears from active snapshots. See [executable command schema](../contracts/requests.schema.json) and [example payloads](../examples).

Seen preserves a note and a repeated Seen from the same participant leaves the revision unchanged. Archive is author-only and requires the current note revision, including changes to Seen state. On conflict, select the note again after the updated snapshot reaches the display. The bridge commits the canonical update and request receipt in one SQLite transaction. The same request within the same principal and board returns the original result. Reusing the ID with different content fails. Archived bodies and Seen entries are kept for 30 days. Compact receipts and request digests remain for the life of the database so even an old offline retry cannot recreate a deleted note.

Clients keep the last confirmed board and briefing plus up to eight FIFO pending commands. Requests get a stable ID before storage and retry with increasing delays up to 16 seconds while a fresh bridge heartbeat is present. A rejection is displayed and removed from the queue. Board snapshots are only applied when their revision advances. A bridge heartbeat refreshes every five seconds. Clients use last-will status or heartbeat age to recognise outages. The ESP32 labels cached data when offline, renders time in its configured timezone, and shows that age is unavailable until NTP supplies a clock. The device's clock does not supply authoritative board times.

Each feed has independent `weather` and `tfl` source objects with `status` (`ok`, `stale`, `unavailable`), `fetched_at`, optional `observed_at` and `attempted_at`, `reason`, `stale_after_seconds` and `data`. Missing readings use null. The type of the TfL payload is `line_status`. Line rows carry affected statuses first, followed by good service and unavailable statuses. The bridge preserves multiple reported disruptions in the line status text when the source supplies them. See the [adapter](discord-integration.md) for field names and expiry.

Hue writes are local to the display. The initial protocol has no remote lighting command topic. Environmental readings stay local and the default sensor supplies absent values. [Environment example](../examples/environment-absent.example.json).
