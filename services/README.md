# Services

Run the persistent bridge with `python -m services.together.bridge`. It owns the SQLite board database, ingests structured briefing data and publishes MQTT snapshots. The optional Discord adapter uses the same board store. See [deployment](../docs/deployment.md).
