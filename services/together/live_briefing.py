"""Fetch the two briefing sources used by Discord-Debrief over HTTPS."""
import hashlib
import json
import logging
import math
import os
import sqlite3
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import partial
from http.client import HTTPException
from time import monotonic
from typing import Callable
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .briefing import commute_profile, number, text, timestamp, weather_data
from .protocol import encode, stamp, utcnow

LOG = logging.getLogger(__name__)
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
TFL_URL = "https://api.tfl.gov.uk/Line/Mode/tube,dlr,overground,elizabeth-line,tram/Status"
WEATHER_INTERVAL = 900
TFL_INTERVAL = 300
ARRIVALS_INTERVAL = 30
HTTP_TIMEOUT = 8
HTTP_LIMIT = 256 * 1024
WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Rime fog", 51: "Light drizzle", 53: "Moderate drizzle",
    55: "Dense drizzle", 56: "Light freezing drizzle", 57: "Dense freezing drizzle",
    61: "Light rain", 63: "Moderate rain", 65: "Heavy rain", 66: "Light freezing rain",
    67: "Heavy freezing rain", 71: "Light snow", 73: "Moderate snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Light rain showers", 81: "Moderate rain showers",
    82: "Heavy rain showers", 85: "Light snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with light hail", 99: "Thunderstorm with heavy hail",
}


def weather_place(device):
    config = device.get("weather")
    if not isinstance(config, dict):
        raise ValueError(f"Configure a weather location for {device['location']}")
    name = text(config.get("name"), 40)
    coordinates = (config.get("latitude"), config.get("longitude"))
    if not name or not all(type(value) in (int, float) and -limit <= value <= limit and math.isfinite(value)
                           for value, limit in zip(coordinates, (90, 180))):
        raise ValueError(f"Supply a weather name and valid coordinates for {device['location']}")
    return name, float(coordinates[0]), float(coordinates[1])


def request_json(url):
    request = Request(url, headers={"Accept": "application/json", "Cache-Control": "no-cache",
                                    "User-Agent": "TogetherDisplay/1.0"})
    with urlopen(request, timeout=HTTP_TIMEOUT) as response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError("Provider did not return JSON")
        data = response.read(HTTP_LIMIT + 1)
    if len(data) > HTTP_LIMIT:
        raise ValueError("Provider response exceeded the size limit")
    return json.loads(data)


def weather_record(latitude, longitude):
    query = urlencode({
        "latitude": latitude, "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "precipitation_probability_max", "forecast_days": 1,
        "temperature_unit": "celsius", "wind_speed_unit": "kmh",
        "timeformat": "unixtime", "timezone": "GMT",
    })
    response = request_json(f"{WEATHER_URL}?{query}")
    units = response["current_units"]
    if (units["temperature_2m"], units["wind_speed_10m"], units["time"]) != ("°C", "km/h", "unixtime"):
        raise ValueError("Unexpected weather units")
    current = response["current"]
    model_time = current["time"]
    if type(model_time) is not int:
        raise ValueError("Weather model time is missing")
    observed = datetime.fromtimestamp(model_time, timezone.utc)
    if observed > utcnow() + timedelta(minutes=5):
        raise ValueError("Weather model time is in the future")
    daily = response.get("daily")
    rain = daily.get("precipitation_probability_max") if isinstance(daily, dict) else None
    code = current.get("weather_code")
    code = code if type(code) is int else None
    raw = {"current_temp": current["temperature_2m"],
           "current_desc": WEATHER_CODES.get(code, "Condition unavailable"),
           "humidity": number(current.get("relative_humidity_2m"), 0, 100),
           "wind": number(current.get("wind_speed_10m"), 0, 400),
           "rain_chance_max": number(rain[0], 0, 100) if isinstance(rain, list) and rain else None}
    if weather_data(raw) is None:
        raise ValueError("No usable weather data")
    return raw, stamp(observed)


def tfl_active(report, now):
    value = report.get("validityPeriods")
    periods = [period for period in value if isinstance(period, dict)] if isinstance(value, list) else []
    if not periods:
        return True
    for period in periods:
        start = timestamp(period.get("fromDate"))
        end = timestamp(period.get("toDate"))
        if start is not None or end is not None:
            if (start is None or start <= now) and (end is None or now < end):
                return True
        elif period.get("isNow") is not False:
            return True
    return False


def tfl_record(api_key):
    url = f"{TFL_URL}?{urlencode({'app_key': api_key})}" if api_key else TFL_URL
    response = request_json(url)
    if not isinstance(response, list):
        raise ValueError("Unexpected TfL response")
    now = utcnow()
    raw = {"good_lines": [], "issues": [], "unknown_lines": []}
    for line in response:
        if not isinstance(line, dict):
            continue
        name = text(line.get("name"), 48)
        reports = line.get("lineStatuses")
        if not name:
            continue
        if not isinstance(reports, list):
            raw["unknown_lines"].append(name)
            continue
        statuses = [(text(item.get("statusSeverityDescription"), 64), text(item.get("reason"), 140))
                    for item in reports if isinstance(item, dict) and tfl_active(item, now)]
        statuses = [item for item in statuses if item[0] and item[0] != "Unknown"]
        issues = [(status, reason) for status, reason in statuses if status != "Good Service"]
        if issues:
            summary = " / ".join(dict.fromkeys(status for status, _ in issues))
            reasons = " / ".join(dict.fromkeys(reason for _, reason in issues if reason))
            raw["issues"].append({"line": name, "status": summary, "reason": reasons})
        elif statuses:
            raw["good_lines"].append(name)
        else:
            raw["unknown_lines"].append(name)
    if not raw["good_lines"] and not raw["issues"]:
        raise ValueError("TfL returned no usable line statuses")
    return raw, None


def arrivals_record(api_key, stop, ids, direction):
    query = {"direction": direction}
    if api_key:
        query["app_key"] = api_key
    joined = ",".join(ids)
    response = request_json(f"https://api.tfl.gov.uk/Line/{joined}/Arrivals/{stop}?{urlencode(query)}")
    if not isinstance(response, list):
        raise ValueError("Unexpected TfL arrivals response")
    now = utcnow()
    predictions = {}
    for row in response:
        if not isinstance(row, dict) or row.get("direction") != direction or row.get("lineId") not in ids:
            continue
        expected = timestamp(row.get("expectedArrival"))
        destination = text(row.get("destinationName") or row.get("towards"), 48)
        line = text(row.get("lineName") or row.get("lineId"), 24)
        if not expected or not now < expected <= now + timedelta(hours=1) or not destination:
            continue
        vehicle = text(row.get("vehicleId"), 32)
        key = (line, vehicle) if vehicle else (line, destination, stamp(expected))
        entry = {"at": stamp(expected), "destination": destination, "line": line}
        if key not in predictions or entry["at"] < predictions[key]["at"]:
            predictions[key] = entry
    return {"arrivals": sorted(predictions.values(), key=lambda row: row["at"])[:4]}, None


def refresh(name, fetch, previous):
    try:
        data, observed = fetch()
    except HTTPError as exc:
        error = f"{name} HTTP {exc.code}"
        exc.close()
    except (OSError, HTTPException, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        LOG.info("%s refresh failed (%s)", name, type(exc).__name__)
        error = f"{name} refresh failed"
    else:
        now = stamp()
        return {"attempted_at": now, "fetched_at": now, "observed_at": observed, "data": data, "error": None}
    LOG.warning("%s", error)
    return {**previous, "attempted_at": stamp(), "error": error}


@dataclass
class Job:
    name: str
    fetch: Callable
    interval: int
    record: dict = field(default_factory=dict)
    due: float = 0
    future: Future | None = None

    def defer(self):
        attempted = timestamp(self.record.get("attempted_at"))
        if attempted:
            delay = 60 if self.record.get("error") else self.interval
            age = max(0, (utcnow() - attempted).total_seconds())
            self.due = monotonic() + max(0, delay - age)


class LiveBriefing:
    def __init__(self, store, devices):
        self.store = store
        self.locations, self.routes = {}, {}
        api_key = os.environ.get("TOGETHER_TFL_APP_KEY")
        self.jobs = {"tfl": Job("TfL", partial(tfl_record, api_key), TFL_INTERVAL)}
        for device in devices:
            name, latitude, longitude = weather_place(device)
            key = "weather:" + hashlib.sha256(encode([latitude, longitude])).hexdigest()
            if key not in self.jobs:
                self.jobs[key] = Job("Open-Meteo", partial(weather_record, latitude, longitude), WEATHER_INTERVAL)
            self.locations[device["location"]] = (name, key)
            commute = commute_profile(device)
            if commute:
                _, stop, ids, direction, _ = commute
                route = "arrivals:" + hashlib.sha256(encode([stop, ids, direction])).hexdigest()
                if route not in self.jobs:
                    self.jobs[route] = Job("TfL arrivals", partial(arrivals_record, api_key, stop, ids, direction),
                                           ARRIVALS_INTERVAL)
                self.routes[device["location"]] = route
        with store.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS live_briefing (source TEXT PRIMARY KEY, record TEXT NOT NULL)")
            for row in db.execute("SELECT source, record FROM live_briefing").fetchall():
                job = self.jobs.get(row["source"])
                if job is None:
                    db.execute("DELETE FROM live_briefing WHERE source=?", (row["source"],))
                    continue
                try:
                    saved = json.loads(row["record"])
                    if isinstance(saved, dict):
                        job.record = saved
                        job.defer()
                except (ValueError, RecursionError):
                    LOG.warning("Could not read saved %s briefing", job.name)
        self.pool = ThreadPoolExecutor(max_workers=len(self.jobs), thread_name_prefix="briefing")

    def poll(self):
        now = monotonic()
        for key, job in self.jobs.items():
            if job.future is None:
                if now >= job.due:
                    job.future = self.pool.submit(refresh, job.name, job.fetch, job.record)
                continue
            if not job.future.done():
                continue
            job.record = job.future.result()
            job.future = None
            job.defer()
            try:
                with self.store.transaction() as db:
                    db.execute("INSERT OR REPLACE INTO live_briefing VALUES (?,?)",
                               (key, encode(job.record).decode("utf-8")))
            except sqlite3.Error:
                LOG.warning("Could not save %s briefing cache", job.name)

    def records(self, location):
        name, key = self.locations[location]
        return (self.jobs[key].record or {"error": "Waiting for Open-Meteo"},
                self.jobs["tfl"].record or {"error": "Waiting for TfL"}, name)

    def arrivals(self, location):
        key = self.routes.get(location)
        if key is None:
            return {}
        return self.jobs[key].record or {"error": "Waiting for TfL arrivals"}

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
