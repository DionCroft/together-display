import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from services.together.briefing import normalize, visible_source, load_record
from services.together.discord_adapter import command_for
from services.together.display import Display
from services.together.mqtt import Settings
from services.together.protocol import MAX_REQUEST, MAX_OUTBOX, MAX_SNAPSHOT, decode, encode, stamp
from services.together.store import Board
from tools.demo import DEVICES

FIXTURE = Path(__file__).resolve().parents[1] / "contracts" / "fixtures" / "debrief-sources.json"


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory(dir=os.environ.get("TOGETHER_TEST_SCRATCH"))
        self.addCleanup(self.scratch.cleanup)
        self.path = Path(self.scratch.name) / "board.sqlite3"
        self.board = Board(self.path, "shared-board", ["person-a", "person-b"])

    def request(self, operation, identity="display-a", **data):
        return {"schema_version": 1, "request_id": str(uuid4()), "operation": operation, "device_id": identity,
                "board_id": "shared-board", **data}

    def test_atomic_duplicate_and_request_id_reuse(self):
        request = self.request("note.create", body="Home by seven")
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: self.board.apply(request, "display-a", "person-a"), range(8)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(len(self.board.snapshot()["notes"]), 1)
        self.assertEqual(self.board.apply({**request, "body": "changed"}, "display-a", "person-a")["error"],
                         "request_id_reused")

    def test_persistent_seen_author_only_revision_and_late_retry(self):
        create = self.request("note.create", body="Home by seven")
        accepted = self.board.apply(create, "display-a", "person-a")
        first = self.board.snapshot()["notes"][0]
        target = {"note_id": accepted["note_id"]}
        seen = self.request("note.seen", "display-b", **target)
        self.board.apply(seen, "display-b", "person-b")
        other = self.request("note.archive", "display-b", expected_revision=2, **target)
        self.assertEqual(self.board.apply(other, "display-b", "person-b")["error"], "author_only")
        old = self.request("note.archive", expected_revision=first["revision"], **target)
        self.assertEqual(self.board.apply(old, "display-a", "person-a")["error"], "revision_conflict")
        restarted = Board(self.path, "shared-board", ["person-a", "person-b"])
        notes = restarted.snapshot()["notes"]
        self.assertEqual(len(notes), 1)
        self.assertIsNone(notes[0]["seen_at"]["person-a"])
        self.assertIsNotNone(notes[0]["seen_at"]["person-b"])
        revision = restarted.snapshot()["revision"]
        restarted.apply(self.request("note.seen", "display-b", **target), "display-b", "person-b")
        self.assertEqual(restarted.snapshot()["revision"], revision)
        archived = self.request("note.archive", expected_revision=notes[0]["revision"], **target)
        restarted.apply(archived, "display-a", "person-a")
        with restarted.transaction() as db:
            db.execute("UPDATE notes SET archived_at='2025-01-01T00:00:00Z'")
        restarted.prune()
        self.assertEqual(restarted.apply(create, "display-a", "person-a"), accepted)
        self.assertEqual(restarted.snapshot()["notes"], [])

    def test_parse_and_identity_bounds(self):
        for payload in (b"[]" , b"\xff", b'{"x":1,"x":2}', b" " * (MAX_REQUEST + 1)):
            with self.subTest(payload=payload[:20]), self.assertRaises(ValueError):
                decode(payload, MAX_REQUEST)
        wrong = self.request("note.create", "display-b", body="wrong")
        self.assertEqual(self.board.apply(wrong, "display-a", "person-a")["error"], "wrong_scope")
        for data in ({"actor_id": "person-b", "body": "x"}, {"body": "x" * 161},
                     {"body": "\u0000"}, {"body": "\ud800"}):
            request = self.request("note.create", **data)
            self.assertEqual(self.board.apply(request, "display-a", "person-a")["error"], "invalid_command")
        self.assertEqual(self.board.snapshot()["notes"], [])

    def test_full_board_rejects_and_remains_bounded(self):
        for _ in range(12):
            request = self.request("note.create", body="🤝" * 160)
            self.assertEqual(self.board.apply(request, "display-a", "person-a")["status"], "accepted")
        extra = self.request("note.create", body="One more")
        self.assertEqual(self.board.apply(extra, "display-a", "person-a")["error"], "board_full")
        self.assertLessEqual(len(encode(self.board.snapshot())), MAX_SNAPSHOT)

    def test_persistent_bounded_offline_queue(self):
        settings = Settings("127.0.0.1", 1883, "shared-board", DEVICES, tls=False)
        path = self.path.with_suffix(".json")
        display = Display(settings, "display-a", "password-for-test", path)
        requests = [display.submit("note.create", body=str(n)) for n in range(MAX_OUTBOX)]
        with self.assertRaisesRegex(ValueError, "queue full"):
            display.submit("note.create", body="too many")
        reconnect = Display(settings, "display-a", "password-for-test", path)
        self.assertEqual(reconnect.inspect()[2], requests)
        with self.assertRaisesRegex(ValueError, "provisioning"):
            Display(settings, "display-b", "password-for-test", path)


class BriefingTest(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)

    def record(self, data, minutes=0, **fields):
        return {"data": data, "fetched_at": stamp(self.now - timedelta(minutes=minutes)), **fields}

    def test_units_and_per_line_availability(self):
        feed = normalize("home", self.record(self.raw["weather"], observed_at="2026-12-07T11:45:00Z"),
                         self.record(self.raw["tfl"]), ["Victoria", "Unknown line"], now=self.now)
        self.assertEqual(feed["weather"]["data"]["temperature_c"], 12.4)
        self.assertEqual(feed["weather"]["observed_at"], "2026-12-07T11:45:00Z")
        self.assertEqual(feed["tfl_kind"], "line_status")
        rows = feed["tfl"]["data"]
        self.assertEqual([line["line"] for line in rows],
                         ["Victoria", "Northern", "Central", "Jubilee", "Unknown line"])
        self.assertEqual([line["status"] for line in rows],
                         ["Minor Delays", "Part Closure", "Good Service", "Good Service", "Unavailable"])

    def test_later_device_clock_can_age_a_cached_feed(self):
        feed = normalize("home", self.record(self.raw["weather"]), self.record(self.raw["tfl"]),
                         ["Central"], now=self.now)
        data = visible_source(feed["tfl"], self.now + timedelta(minutes=16))
        self.assertEqual(data["status"], "stale")
        self.assertEqual(data["fetched_at"], stamp(self.now))
        self.assertEqual(next(row["status"] for row in data["data"] if row["line"] == "Central"),
                         "Good Service")

    def test_failed_refresh_stale_and_empty_tfl_unavailable(self):
        weather = self.record(self.raw["weather"], 3, attempted_at=stamp(self.now), error="timeout")
        tfl = self.record({"good_lines": [], "issues": []})
        feed = normalize("home", weather, tfl, ["Central"], now=self.now)
        self.assertEqual(feed["weather"]["status"], "stale")
        self.assertEqual(feed["weather"]["reason"], "timeout")
        self.assertEqual(feed["tfl"]["status"], "unavailable")
        self.assertIsNone(feed["tfl"]["data"])

    def test_missing_sources_and_future_timestamp(self):
        tfl = self.record(self.raw["tfl"], -60)
        feed = normalize("home", load_record(Path("does-not-exist.example")), tfl, ["Central"], now=self.now)
        for source in ("weather", "tfl"):
            self.assertEqual(feed[source]["status"], "unavailable")
            self.assertIsNone(feed[source]["data"])


class DiscordTest(unittest.TestCase):
    def test_restricted_identity_and_repeatable_interaction_key(self):
        config = {"board": "shared-board", "guild_id": 21, "channel_id": 42, "users": {"1": "person-a"}}
        for guild, channel, user in ((1, 42, 1), (21, 1, 1), (21, 42, 2)):
            self.assertIsNone(command_for(config, guild, channel, user, 10, "note.create", body="a"))
        a = command_for(config, 21, 42, 1, 10, "note.create", body="a")
        b = command_for(config, 21, 42, 1, 10, "note.create", body="a")
        self.assertEqual(a, b)
        self.assertEqual(a[1]["device_id"], "discord-person-a")
