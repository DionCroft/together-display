# Services boundary

Implementation is pending. Add the persistent Python bridge, SQLite data model, MQTT transport and Discord/debrief adapters here. Keep source normalization and board command handling independently testable.

The bridge owns canonical note state; the broker carries snapshots and requests. A failure to publish must not discard the committed database change. Reconcile and republish on restart. Simulator/test modes must use explicit fake credentials and labelled fixtures, and must not send live Discord messages by default.

See [architecture](../docs/architecture.md), [protocol](../docs/protocol.md) and [integration](../docs/discord-integration.md).
