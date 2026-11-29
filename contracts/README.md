# Contracts

Add executable, versioned schemas for board requests/results/snapshots, per-source briefing data, capability state and optional remote lighting commands during the first implementation stage.

[The transport proposal](../docs/protocol.md) defines the intended semantics and initial resource bounds. Files in `examples/` are documentation examples only. They have been checked for valid JSON, but there is no executable schema or application compatibility claim yet.

Keep fixtures and schema tests with the implementation. Verify real failure modes: duplicate request IDs, old revisions, archived-note retries, invalid/oversized Unicode payloads, unavailable sensor values and source timestamps that must remain stale after republication.
