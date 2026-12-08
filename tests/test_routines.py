import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from services.together.briefing import upcoming
from services.together.live_briefing import arrivals_record
from services.together.protocol import stamp
from services.together.routines import clock_minutes, local_deadline, quiet_active
from services.together.store import Board

NOW = datetime(2026, 12, 8, 8, tzinfo=timezone.utc)


class SharedRoutinesTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=os.environ.get("TOGETHER_TEST_SCRATCH"))
        self.addCleanup(scratch.cleanup)
        self.board = Board(Path(scratch.name) / "board.sqlite3", "shared-board", ("person-a", "person-b"))

    def apply(self, operation, who="a", now=NOW, **fields):
        device = "display-" + who
        req = {"schema_version": 1, "request_id": str(uuid4()), "device_id": device,
               "board_id": "shared-board", "operation": operation, **fields}
        with patch("services.together.store.utcnow", return_value=now):
            return self.board.apply(req, device, "person-" + who), req

    def test_availability_is_seen_replaced_and_expires(self):
        first, req = self.apply("status.set", minutes=30)
        self.assertEqual(first["status"], "accepted")
        seen, _ = self.apply("note.seen", "b", note_id=first["note_id"])
        self.assertEqual(seen["status"], "accepted")
        old = self.board.snapshot()["updates"][0]
        self.assertEqual(old["seen_at"]["person-b"], stamp(NOW))
        newer, _ = self.apply("status.set", minutes=60, now=NOW + timedelta(minutes=1))
        self.assertEqual(self.board.apply(req, "display-a", "person-a"), first)
        snapshot = self.board.snapshot()
        self.assertEqual([row["note_id"] for row in snapshot["updates"]], [newer["note_id"]])
        self.assertIsNone(snapshot["updates"][0]["seen_at"]["person-b"])
        expiry = NOW + timedelta(minutes=61)
        with patch("services.together.store.stamp", return_value=stamp(expiry)):
            self.board.expire()
        self.assertEqual(self.board.snapshot()["updates"], [])
        self.assertGreater(self.board.snapshot()["revision"], snapshot["revision"])

    def test_targeted_reminders_are_due_and_acknowledged_per_home(self):
        due = NOW + timedelta(minutes=5)
        created, _ = self.apply("reminder.create", body="Kettle", target="partner", due_at=stamp(due))
        key = created["note_id"]
        early, _ = self.apply("note.seen", "b", note_id=key)
        self.assertEqual(early["error"], "reminder_not_due")
        wrong, _ = self.apply("note.seen", "a", now=due, note_id=key)
        self.assertEqual(wrong["error"], "reminder_for_other_home")
        expected, _ = self.apply("note.seen", "b", now=due, note_id=key)
        self.assertEqual(expected["status"], "accepted")
        reminder = self.board.snapshot()["reminders"][0]
        self.assertEqual(reminder["seen_at"], {"person-a": None, "person-b": stamp(due)})

        both, _ = self.apply("reminder.create", body="Dinner", target="both", delay_minutes=5)
        for who in ("a", "b"):
            ack, _ = self.apply("note.seen", who, now=due, note_id=both["note_id"])
            self.assertEqual(ack["status"], "accepted")
        current = next(row for row in self.board.snapshot()["reminders"] if row["note_id"] == both["note_id"])
        self.assertEqual(current["recipient"], "both")
        self.assertEqual(current["seen_at"], {"person-a": stamp(due), "person-b": stamp(due)})
        distant, _ = self.apply("reminder.create", body="Too far", target="both",
                                due_at=stamp(NOW + timedelta(days=31)))
        self.assertEqual(distant["error"], "invalid_due_time")


class ClockAndCommuteTest(unittest.TestCase):
    def test_london_quiet_hours_span_midnight(self):
        start, end = clock_minutes("22:30"), clock_minutes("07:00")
        for hours, minutes, expected in [(22, 29, False), (22, 30, True), (0, 10, True), (7, 0, False)]:
            self.assertEqual(quiet_active(NOW.replace(hour=hours, minute=minutes), start, end), expected)
        self.assertFalse(quiet_active(NOW.replace(hour=0), start, end, enabled=False))
        zone = ZoneInfo("Europe/London")
        self.assertEqual(local_deadline("2026-07-09T09:00", zone).hour, 8)
        for value in ("2026-03-29T01:30", "2026-10-25T01:30"):
            with self.assertRaises(ValueError):
                local_deadline(value, zone)

    def test_predictions_filter_direction_and_choose_two_upcoming_trains(self):
        def train(minutes, vehicle, destination="West Ruislip", direction="inbound", line="central"):
            return {"lineId": line, "vehicleId": vehicle, "destinationName": destination,
                    "direction": direction, "expectedArrival": stamp(NOW + timedelta(minutes=minutes))}

        response = [train(9, "two"), train(10, "one"), train(4, "one"), train(1, "wrong-direction", direction="outbound"),
                    train(2, "wrong-line", line="jubilee"), train(-1, "gone"), train(14, "three")]
        with patch("services.together.live_briefing.request_json", return_value=response) as fetch, \
                patch("services.together.live_briefing.utcnow", return_value=NOW):
            data, _ = arrivals_record(None, "940GZZLUSTD", ("central",), "inbound")
        fetch.assert_called_once_with("https://api.tfl.gov.uk/Line/central/Arrivals/940GZZLUSTD?direction=inbound")
        arrivals = data["arrivals"]
        self.assertEqual([row["at"] for row in upcoming(arrivals, NOW)],
                         [stamp(NOW + timedelta(minutes=n)) for n in (4, 9)])
        self.assertEqual([row["at"] for row in upcoming(arrivals, NOW + timedelta(minutes=4))],
                         [stamp(NOW + timedelta(minutes=n)) for n in (9, 14)])
