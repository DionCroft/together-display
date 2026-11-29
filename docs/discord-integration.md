# Existing Discord-Debrief integration

Repository: [DionCroft/Discord-Debrief](https://github.com/DionCroft/Discord-Debrief). Inspected on 29 November 2026; re-inspect before implementing an adapter.

The inspected [london_brief_data.py](https://github.com/DionCroft/Discord-Debrief/blob/main/london_brief_data.py) contains `collect_brief_data(config, compact=False)`, which returns structured weather, TfL, air-quality, news and alert data before `build_brief_from_data` formats it. The inspected file blob was `0e163d5081b2af2ec56cc2dfe12f9c957096ee5c`.

This is the useful integration boundary. Consume or export the structured data and build a separate compact display payload. Do not parse the human-readable Discord report back into device fields. Avoid copying the complete existing project into this repository.

The script's `main()` collects data, formats it, optionally delivers to Discord and exits. An unsuccessful Discord delivery can raise `SystemExit(1)` before subsequent history updates. Design the display-output path so a failed Discord send cannot silently suppress an otherwise available display update, and vice versa. Collection and publishing should expose independent results.

The existing report sender is not an always-running Discord Gateway listener. Interactive board commands need the new persistent bridge, using a maintained Discord library or an authenticated interactions endpoint. A webhook used for posting reports does not itself provide a channel reader.

Prefer a small documented adapter, an explicit exported JSON contract or a separately reviewable patch in the existing repository. Do not edit its deployment, production configuration or channels while implementing this starter. Unit-test normalization using representative fixtures with absent/failed sources as well as valid data. Configure separate location/line preferences instead of assuming both homes share the collector's hard-coded London coordinates.

Keep bot credentials server-side. If using channel-message reads or native pins, verify current intents, permissions, endpoints and deletion/reconciliation behaviour against [Discord's developer documentation](https://docs.discord.com/developers/intro). Do not rely on an old pinning-permission example. A button request to the owned service is not implemented by posting another bot's slash-command text.

The first complete slice can use a simulated Discord adapter. Clearly label it, then add real credentials and live channel operations only when authorized.
