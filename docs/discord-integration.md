# Discord and briefing integration

The inspected Discord-Debrief `main` was [eb54caa64fd6cb693f077035c89cb2b5c444d2d7](https://github.com/DionCroft/Discord-Debrief/tree/eb54caa64fd6cb693f077035c89cb2b5c444d2d7). In [london_brief_data.py](https://github.com/DionCroft/Discord-Debrief/blob/eb54caa64fd6cb693f077035c89cb2b5c444d2d7/london_brief_data.py), `collect_brief_data` calls `get_weather` and `get_tfl` and hands structured dictionaries to formatters. Weather exposes current temperature, description, relative humidity, wind and daily rainfall probability. TfL produces `good_lines` and `issues` with line, status and reason. Its status collector selects the first status reported for each line. The report also collects unrelated data and exits after delivery.

## Live providers

The simulator fetches the same Open-Meteo and TfL sources directly by default. It converts the provider responses to the collector's structured weather and TfL shapes before the existing feed adapter. It refreshes each distinct weather location every 15 minutes and the shared TfL feed every five minutes. Direct TfL requests cover Tube, DLR, London Overground, Elizabeth line and Tram. The displays group affected lines first, then Good Service, then unavailable. Per-device line lists are display preferences within each group. Direct requests preserve multiple disruption descriptions when TfL reports them for one line. When TfL supplies validity times, only reports active at the fetch time are shown as current disruptions. Failed refreshes retry after one minute and retain the last successful payload and its original timestamp in SQLite. Live fetches run independently of the board. Set the optional server environment variable `TOGETHER_TFL_APP_KEY` if your TfL usage requires a registered key.

Use `--live-briefing` on the bridge and supply the per-device `weather` field from [bridge.example.json](../examples/bridge.example.json). Use `--feed-dir` instead when Discord-Debrief runs the exporters below. The simulator accepts its own `--feed-dir` flag for the same input.

## Independent device export

Review [0001-export-together-briefing.patch](../integrations/discord-debrief/0001-export-together-briefing.patch) against the inspected commit. From a separate local Discord-Debrief checkout:

```sh
git apply --check /path/to/together-display/integrations/discord-debrief/0001-export-together-briefing.patch
git apply /path/to/together-display/integrations/discord-debrief/0001-export-together-briefing.patch
```

Run `python together_feed_export.py --directory /var/lib/together/feeds tfl` centrally every five minutes. From private configuration run `python together_feed_export.py --directory /var/lib/together/feeds weather --location location-a --lat "$HOME_A_LAT" --lon "$HOME_A_LON"` for A and equivalent arguments for B, for example every 20 minutes. Keep same-source jobs from overlapping. These independent jobs use the same collectors, skip Discord and preserve the bot's report schedule. Each source writes one atomically replaced file. A failed refresh exits nonzero and carries forward the last successful reading and its timestamp, if present. A report failure cannot suppress these jobs and a device export failure cannot suppress a scheduled report.

The bridge reads `location-a.weather.json`, `location-b.weather.json` and shared `tfl.json`, then applies each device's configured TfL line list. Choose distinct locations to publish distinct filters. Each file has `schema_version`, `attempted_at`, `fetched_at`, optional `observed_at`, `data` and `error`. The feed labels Open-Meteo's UTC model time separately from fetch time. TfL has a fetch timestamp only. Missing data is unavailable, while a last successful reading is stale after any fetch failure or after 60 minutes for weather and 15 minutes for TfL. A line missing from a partial response is shown as unavailable. The [fixture](../contracts/fixtures/debrief-sources.json) represents the collector shape and is labelled demo data when published by the demo launcher.

## Optional private slash commands

Install `requirements-discord.txt` and add `--discord /etc/together/discord.json` to the bridge command only when enabling live registration. Set `TOGETHER_DISCORD_TOKEN` for a separate Discord application. Copy [discord.example.json](../examples/discord.example.json), configure the single guild and private text channel, and map the two allowed Discord user IDs to the existing board participants.

Install the bot to that guild with the `bot` and `applications.commands` scopes. Restrict command availability to the private channel in guild integration settings and give the bot access to that channel. The adapter needs no privileged Gateway intents, message history, pin or management permissions. At startup it synchronizes guild-scoped commands through discord.py. Command handlers additionally check guild, channel and user IDs and reply ephemerally. It recognizes `/together-pin`, `/together-photo`, `/together-seen`, `/together-archive` and `/together-board`. Use the latter to see note IDs and the current revision for archive. Use **/together-photo** with a JPEG or PNG and an optional caption. The bridge checks the participant before fetching the attachment, accepts one still image up to 8 MiB and 24 megapixels, and produces a JPEG with a maximum 416-pixel edge. The copy omits EXIF and stays in SQLite while the note is pinned, so expiry of the original Discord attachment URL does not affect it. **Open photo** loads it into the display viewer. Either person can tap **Seen**. The author can archive it from the Board. The bridge removes its active photo data on archive, and the display retains one downloaded image for opening a pinned photo while offline.

The board store handles persistence and updates MQTT displays. [Discord application commands](https://docs.discord.com/developers/interactions/application-commands) and [receiving interactions](https://docs.discord.com/developers/interactions/receiving-and-responding).

Run the standard demo and host tests without a bot token. Live guild registration, live messages and the user's existing scheduled notifier require separate operational configuration.
