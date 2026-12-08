"""Normalize Discord-Debrief's structured sources before Discord formatting."""
import logging
import math
import re
from datetime import datetime, timedelta
from pathlib import Path

from .mqtt import publish
from .protocol import decode, encode, stamp, utcnow

LOG = logging.getLogger(__name__)
WEATHER_TTL = 3600
TFL_TTL = 900
ARRIVALS_TTL = 90
INPUT_LIMIT = 32768


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else None
    except ValueError:
        return None


def text(value, size):
    return "".join(c if c.isprintable() else " " for c in value).strip()[:size] if isinstance(value, str) else ""


def number(value, lo, hi):
    if type(value) in (int, float) and lo <= value <= hi and math.isfinite(value):
        return round(value, 1)
    return None


def weather_data(raw):
    temp = number(raw.get("current_temp"), -100, 70)
    description = text(raw.get("current_desc"), 64)
    if temp is None or not description:
        return None
    return {"temperature_c": temp, "description": description,
            "humidity_percent": number(raw.get("humidity"), 0, 100),
            "wind_kph": number(raw.get("wind"), 0, 400),
            "rain_probability_percent": number(raw.get("rain_chance_max"), 0, 100)}


def tfl_group(status):
    if status == "Good Service":
        return 1
    if status in ("Unknown", "Unavailable"):
        return 2
    return 0


def wire_text(value, limit):
    return text(value, limit).encode()[:limit].decode(errors="ignore")


def tfl_data(raw, selected):
    available = {}
    good, issues = raw.get("good_lines"), raw.get("issues")
    if not isinstance(good, list) or not isinstance(issues, list):
        return None

    def put(name, status, reason):
        key = name.casefold()
        previous = available.get(key)
        if name and (previous is None or tfl_group(status) <= tfl_group(previous["status"])):
            available[key] = {"line": name, "status": status, "reason": reason}

    for line in good:
        put(wire_text(line, 48), "Good Service", None)
    for issue in issues:
        if isinstance(issue, dict):
            put(wire_text(issue.get("line"), 48), wire_text(issue.get("status"), 104) or "Unknown",
                wire_text(issue.get("reason"), 100) or None)
    if not any(tfl_group(line["status"]) != 2 for line in available.values()):
        return None
    unknown = raw.get("unknown_lines")
    if isinstance(unknown, list):
        for line in unknown:
            put(wire_text(line, 48), "Unavailable", "No status for this line")
    preferred = {name.casefold(): rank for rank, name in enumerate(selected)}
    for name in selected:
        put(wire_text(name, 48), "Unavailable", "No status for this line")
    # The active rail and tram network fits comfortably within this display payload.
    lines = sorted(available.values(), key=lambda line: (
        tfl_group(line["status"]), preferred.get(line["line"].casefold(), len(preferred)),
        line["line"].casefold(),
    ))[:40]
    if len(encode(lines)) > 13000:
        for line in lines:
            line["reason"] = None
    return lines


def source(record, ttl, convert, now):
    raw = record.get("data")
    fetched = timestamp(record.get("fetched_at"))
    attempted = timestamp(record.get("attempted_at"))
    observed = timestamp(record.get("observed_at"))
    reason = text(record.get("error"), 96) or None
    data = convert(raw) if isinstance(raw, dict) and fetched and fetched <= now + timedelta(minutes=5) else None
    severity = "ok" if data is not None else "unavailable"
    if severity == "unavailable":
        reason = reason or "No usable source data"
    value = {"status": severity, "fetched_at": stamp(fetched) if fetched else None,
             "attempted_at": stamp(attempted) if attempted else None,
             "observed_at": stamp(observed) if observed else None,
             "stale_after_seconds": ttl, "reason": reason, "data": data}
    current = visible_source(value, now)
    return {key: current[key] for key in value}


def visible_source(value, now=None):
    now = now or utcnow()
    updated = timestamp(value["fetched_at"])
    observed = timestamp(value.get("observed_at"))
    age = max(0, int((now - updated).total_seconds())) if updated else None
    value = {**value, "age_seconds": age}
    elapsed = value["stale_after_seconds"]
    source_old = observed is not None and (now - observed).total_seconds() >= elapsed
    if value["data"] is not None and (value["reason"] or age is None or age >= elapsed or source_old):
        value["status"] = "stale"
        value["reason"] = value["reason"] or ("Source time is old" if source_old else "Update overdue")
    return value


def normalize(location, weather, tfl, lines, *, now=None, demo=False):
    now = now or utcnow()
    selected = list(dict.fromkeys(text(x, 48) for x in lines if text(x, 48)))[:8]
    return {"schema_version": 1, "demo": demo, "location_id": location, "tfl_kind": "line_status",
            "weather": source(weather, WEATHER_TTL, weather_data, now),
            "tfl": source(tfl, TFL_TTL, lambda data: tfl_data(data, selected), now)}


def load_record(path):
    try:
        with path.open("rb") as file:
            record = decode(file.read(INPUT_LIMIT + 1), INPUT_LIMIT)
        if record.get("schema_version") == 1:
            return record
    except (OSError, ValueError, RecursionError):
        pass
    return {"error": "Source file missing or invalid"}


def commute_profile(device):
    cfg = device.get("commute")
    if cfg is None:
        return None
    if isinstance(cfg, dict):
        station = text(cfg.get("station"), 40)
        stop = cfg.get("stop")
        ids = cfg.get("line_ids")
        direction = cfg.get("direction")
        label = text(cfg.get("direction_label"), 20)
        if (station and label and isinstance(stop, str) and re.fullmatch(r"[A-Z0-9]{5,24}", stop)
                and isinstance(ids, list) and 1 <= len(ids) <= 3
                and all(isinstance(i, str) and re.fullmatch(r"[a-z0-9-]{1,24}", i) for i in ids)
                and direction in ("inbound", "outbound")):
            return station, stop, tuple(dict.fromkeys(ids)), direction, label
    raise ValueError(f"Invalid saved commute for {device['location']}")


def commute_key(line):
    return re.sub("[^a-z0-9]", "", line.casefold().removesuffix(" line"))


def upcoming(values, now):
    future = []
    for train in values:
        arrival = timestamp(train["at"])
        if arrival and arrival > now:
            future.append(train)
            if len(future) == 2:
                break
    return future


def commute_source(profile, record, line_status, now):
    station, _, ids, _, label = profile
    keys = {commute_key(i) for i in ids}
    value = source(record, ARRIVALS_TTL, lambda raw: raw.get("arrivals"), now)
    alerts = [{"line": row["line"], "status": row["status"]} for row in line_status["data"] or []
              if commute_key(row["line"]) in keys]
    return {**value, "station": station, "direction": label, "alerts": alerts,
            "alerts_status": line_status["status"], "alerts_fetched_at": line_status["fetched_at"]}


class FeedPublisher:
    def __init__(self, bridge, directory=None, demo=False, live=None):
        self.bridge, self.directory, self.demo, self.live = bridge, directory, demo, live
        self.commutes = {device["location"]: commute_profile(device)
                         for device in bridge.settings.devices.values()}
        if demo:
            fixture_dir = Path(__file__).resolve().parents[2] / "contracts" / "fixtures"
            self.fixture = load_record(fixture_dir / "debrief-sources.json")
            self.initial = utcnow()

    def poll(self):
        if self.live is not None:
            self.live.poll()
        client, settings = self.bridge.client, self.bridge.settings
        if not client or not client.is_connected():
            return
        now = utcnow()
        shared = load_record(self.directory / "tfl.json") if self.directory else {}
        for device in settings.devices.values():
            location = device["location"]
            weather = load_record(self.directory / (location + ".weather.json")) if self.directory else {}
            tfl = shared
            weather_name = None
            if self.live is not None:
                weather, tfl, weather_name = self.live.records(location)
            elif self.directory and isinstance(device.get("weather"), dict):
                weather_name = text(device["weather"].get("name"), 40) or None
            if self.demo:
                weather = {"data": self.fixture["weather"], "fetched_at": stamp(self.initial),
                           "observed_at": stamp(self.initial - timedelta(minutes=10))}
                tfl = {"data": self.fixture["tfl"], "fetched_at": stamp(self.initial)}
                if location == "location-b":
                    weather = {"error": "Demo source unavailable"}
                    tfl["fetched_at"] = stamp(self.initial - timedelta(minutes=35))
            payload = normalize(location, weather, tfl, device.get("lines", ()), now=now, demo=self.demo)
            if self.live is not None or self.directory:
                payload["providers"] = {"weather": "Open-Meteo", "tfl": "TfL"}
            if weather_name:
                payload["weather_location"] = weather_name
            profile = self.commutes[location]
            if profile:
                arrivals = self.live.arrivals(location) if self.live is not None else {}
                if self.demo:
                    arrivals = {"fetched_at": stamp(self.initial), "data": {"arrivals": [
                        {"destination": "Ealing Broadway", "line": "Central",
                         "at": stamp(self.initial + timedelta(minutes=4))},
                        {"destination": "West Ruislip", "line": "Central",
                         "at": stamp(self.initial + timedelta(minutes=9))},
                    ]}}
                payload["commute"] = commute_source(profile, arrivals, payload["tfl"], now)
            if publish(client, settings.feed_topic(location), payload, True).rc:
                LOG.warning("Could not enqueue briefing for %s", location)
