import os
import re
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

from services.together.bridge import Bridge
from services.together.mqtt import Settings
from services.together.phone import PhoneServer
from tools.connect_codes import matrix, wifi_join
from tools.demo import DEVICES


class PhoneTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=os.environ.get("TOGETHER_TEST_SCRATCH"))
        self.addCleanup(scratch.cleanup)
        self.bridge = Bridge(Settings("127.0.0.1", 1883, "shared-board", DEVICES, tls=False),
                             Path(scratch.name) / "board.sqlite3")
        self.token = "a" * 24
        self.server = PhoneServer(self.bridge, {"bind": "127.0.0.1", "port": 0,
                                                "tokens": {"display-b": self.token}})
        self.server.start()
        self.addCleanup(self.server.close)
        self.url = f"http://127.0.0.1:{self.server.server_port}/send/"

    def visit(self, token, values=None):
        body = urlencode(values).encode() if values is not None else None
        with urlopen(self.url + token, data=body, timeout=5) as response:
            return response.read().decode(), response.headers

    def test_phone_form_pins_once_under_assigned_person(self):
        page, headers = self.visit(self.token)
        self.assertIn("Pin a note as Display B", page)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        request = re.search(r'name="request_id" value="([^"]+)"', page)[1]
        form = {"request_id": request, "body": "Tea\r\nready"}
        for _ in range(2):
            reply, _ = self.visit(self.token, form)
            self.assertIn("Note pinned", reply)
        notes = self.bridge.board.snapshot()["notes"]
        self.assertEqual([(n["author_id"], n["body"]) for n in notes], [("person-b", "Tea\nready")])

    def test_phone_schedules_one_reminder_for_the_other_home(self):
        self.url = self.url.replace("/send/", "/remind/")
        page, _ = self.visit(self.token)
        self.assertIn("Schedule reminder as Display B", page)
        request = re.search(r'name="request_id" value="([^"]+)"', page)[1]
        due = (datetime.now(ZoneInfo("Europe/London")) + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
        for _ in range(2):
            reply, _ = self.visit(self.token, {"request_id": request, "body": "Put the bins out",
                                              "due": due, "target": "partner"})
            self.assertIn("Reminder scheduled", reply)
        rows = self.bridge.board.snapshot()["reminders"]
        self.assertEqual([(row["author_id"], row["recipient"]) for row in rows], [("person-b", "person-a")])

    def test_unknown_link_and_forged_sender_fail(self):
        form = {"request_id": str(uuid4()), "body": "wrong identity"}
        with self.assertRaises(HTTPError) as rejected:
            self.visit("b" * 24, form)
        self.assertEqual(rejected.exception.code, 404)
        with self.assertRaises(HTTPError) as rejected:
            self.visit(self.token, {**form, "person_id": "person-a"})
        self.assertEqual(rejected.exception.code, 400)
        self.assertEqual(self.bridge.board.snapshot()["notes"], [])


class QrTest(unittest.TestCase):
    def test_wifi_fields_escape_reserved_characters_and_support_open_network(self):
        code = wifi_join({"ssid": "Guest; Wi-Fi", "password": '1234:"abcd\\', "hidden": True})
        self.assertEqual(code, r'WIFI:S:Guest\; Wi-Fi;T:WPA;P:1234\:\"abcd\\;H:true;;')
        self.assertEqual(wifi_join({"ssid": "Guest"}), "WIFI:S:Guest;T:nopass;;")
        with self.assertRaises(ValueError):
            wifi_join({"ssid": "Guest", "password": "short"})

    def test_matrix_has_scan_quiet_zone(self):
        code = matrix("http://127.0.0.1:12345/send/" + "a" * 24)
        self.assertTrue(any(any(row) for row in code[4:-4]))
        self.assertTrue(all(not any(row) for row in code[:4] + code[-4:]))
        self.assertTrue(all(not any(row[:4] + row[-4:]) for row in code))
