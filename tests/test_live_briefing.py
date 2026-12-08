import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from services.together.briefing import normalize
from services.together.live_briefing import LiveBriefing, refresh, tfl_record, weather_record
from services.together.protocol import stamp
from services.together.store import Board
from tools.demo import DEVICES

NOW = datetime(2026, 12, 7, 23, 30, tzinfo=timezone.utc)
WEATHER = {"current_temp": 7.2, "current_desc": "Overcast"}
TFL = {"good_lines": ["Jubilee"], "issues": []}


class LiveSourceTest(unittest.TestCase):
    def test_weather_keeps_model_time_separate_and_checks_units(self):
        response = {
            "current_units": {"temperature_2m": "°C", "wind_speed_10m": "km/h", "time": "unixtime"},
            "current": {"time": int(NOW.timestamp()), "temperature_2m": 7.2,
                        "relative_humidity_2m": float("nan"), "weather_code": 3, "wind_speed_10m": 8.6},
            "daily": {"precipitation_probability_max": [20]},
        }
        with patch("services.together.live_briefing.request_json", return_value=response), \
                patch("services.together.live_briefing.utcnow", return_value=NOW):
            raw, model_time = weather_record(51.5072, -0.1276)
            self.assertEqual(raw["current_temp"], 7.2)
            self.assertEqual(raw["current_desc"], "Overcast")
            self.assertIsNone(raw["humidity"])
            self.assertEqual(model_time, stamp(NOW))
            response["current_units"]["temperature_2m"] = "°F"
            with self.assertRaisesRegex(ValueError, "units"):
                weather_record(51.5072, -0.1276)

    def test_tfl_prefers_reported_disruption_and_rejects_empty_response(self):
        response = [
            {"name": "Central", "lineStatuses": [
                {"statusSeverityDescription": "Good Service"},
                {"statusSeverityDescription": "Minor Delays", "reason": "Incident"},
                {"statusSeverityDescription": "Part Closure", "reason": "Works"}]},
            {"name": "Victoria", "lineStatuses": []},
        ]
        with patch("services.together.live_briefing.request_json", return_value=response):
            data, observed_at = tfl_record(None)
            self.assertIsNone(observed_at)
            self.assertEqual(data["good_lines"], [])
            self.assertEqual(data["issues"], [
                {"line": "Central", "status": "Minor Delays / Part Closure", "reason": "Incident / Works"}])
            self.assertEqual(data["unknown_lines"], ["Victoria"])
            response.clear()
            with self.assertRaisesRegex(ValueError, "no usable"):
                tfl_record(None)

    def test_only_current_tfl_validity_windows_count_as_disruptions(self):
        def status(name, start, end, is_now):
            return {"statusSeverityDescription": name, "validityPeriods": [
                {"fromDate": stamp(NOW + timedelta(minutes=start)),
                 "toDate": stamp(NOW + timedelta(minutes=end)), "isNow": is_now},
            ]}

        future = status("Planned Closure", 5, 20, False)
        expired = status("Part Closure", -30, -5, False)
        current = status("Minor Delays", -5, 5, False)
        data = [
            {"name": "Bakerloo", "lineStatuses": [future, {"statusSeverityDescription": "Good Service"}]},
            {"name": "Central", "lineStatuses": [expired, current]},
            {"name": "Jubilee", "lineStatuses": [future]},
        ]
        with patch("services.together.live_briefing.request_json", return_value=data), \
                patch("services.together.live_briefing.utcnow", return_value=NOW):
            result, _ = tfl_record(None)
        self.assertEqual(result["good_lines"], ["Bakerloo"])
        self.assertEqual(result["issues"], [{"line": "Central", "status": "Minor Delays", "reason": ""}])
        self.assertEqual(result["unknown_lines"], ["Jubilee"])

    def test_failure_preserves_actual_fetch_and_model_time(self):
        previous = {"data": WEATHER, "fetched_at": stamp(NOW), "observed_at": stamp(NOW)}
        with patch("services.together.live_briefing.stamp", return_value=stamp(NOW + timedelta(minutes=1))):
            failed = refresh("Open-Meteo", self.fail_source, previous)
        result = normalize("home", failed, {}, ["Central"], now=NOW + timedelta(minutes=1))["weather"]
        self.assertEqual(result["status"], "stale")
        self.assertEqual(result["fetched_at"], stamp(NOW))
        self.assertEqual(result["observed_at"], stamp(NOW))
        self.assertEqual(result["attempted_at"], stamp(NOW + timedelta(minutes=1)))
        self.assertEqual(result["data"]["temperature_c"], 7.2)

    @staticmethod
    def fail_source():
        raise TimeoutError("Mock outage")

    def test_new_fetch_with_old_model_timestamp_is_stale(self):
        old = {"data": WEATHER, "fetched_at": stamp(NOW), "observed_at": stamp(NOW - timedelta(hours=2))}
        result = normalize("home", old, {}, ["Central"], now=NOW)["weather"]
        self.assertEqual(result["status"], "stale")
        self.assertEqual(result["reason"], "Source time is old")

    def test_shared_location_fetches_once_and_survives_bridge_restart(self):
        with TemporaryDirectory(dir=os.environ.get("TOGETHER_TEST_SCRATCH")) as root:
            db = Board(Path(root) / "board.sqlite3", "shared-board", ("person-a", "person-b"))
            with patch("services.together.live_briefing.weather_record", return_value=(WEATHER, stamp())) as weather, \
                    patch("services.together.live_briefing.tfl_record", return_value=(TFL, None)) as tfl, \
                    patch("services.together.live_briefing.arrivals_record",
                          return_value=({"arrivals": []}, None)) as arrivals:
                live = LiveBriefing(db, DEVICES.values())
                try:
                    end = monotonic() + 3
                    while monotonic() < end:
                        live.poll()
                        first, travel, _ = live.records("location-a")
                        arrival = live.arrivals("location-a")
                        if first.get("data") and travel.get("data") and arrival.get("data"):
                            break
                        sleep(0.01)
                    self.assertEqual(first["data"], WEATHER)
                    self.assertEqual(travel["data"], TFL)
                    self.assertEqual(live.records("location-b")[:2], (first, travel))
                    self.assertEqual(live.arrivals("location-b"), arrival)
                    self.assertEqual(arrival["data"], {"arrivals": []})
                finally:
                    live.close()
                restored = LiveBriefing(db, DEVICES.values())
                try:
                    restored.poll()
                    self.assertEqual(restored.records("location-a")[:2], (first, travel))
                    weather.assert_called_once()
                    tfl.assert_called_once()
                    arrivals.assert_called_once()
                    self.assertEqual(restored.arrivals("location-b"), arrival)
                finally:
                    restored.close()


if __name__ == "__main__":
    unittest.main()
