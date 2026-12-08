"""Start a loopback MQTT broker, the bridge and two simulated touch displays."""
import argparse
import asyncio
import json
import logging
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4
from zoneinfo import ZoneInfo

from services.together.briefing import commute_profile, tfl_group, timestamp
from services.together.display import Display
from services.together.live_briefing import weather_place
from services.together.mqtt import Settings, publish
from services.together.phone import private_ipv4
from services.together.protocol import utcnow
from services.together.routines import clock_minutes
from tools.connect_codes import wifi_codes

LONDON = {"name": "Central London", "latitude": 51.5072, "longitude": -0.1276}
STRATFORD = {"station": "Stratford", "stop": "940GZZLUSTD", "line_ids": ["central"],
             "direction": "inbound", "direction_label": "Westbound"}
DEVICES = {
    "display-a": {"person": "person-a", "location": "location-a", "name": "Display A",
                  "timezone": "Europe/London", "lines": ["Central", "Victoria"], "weather": LONDON, "commute": STRATFORD},
    "display-b": {"person": "person-b", "location": "location-b", "name": "Display B",
                  "timezone": "Europe/London", "lines": ["Jubilee", "Northern"], "weather": LONDON, "commute": STRATFORD},
}


def configured_devices(path):
    if path is None:
        return DEVICES
    overrides = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(overrides, dict) or overrides.keys() - DEVICES.keys():
        raise ValueError("Locations file must contain display-a and/or display-b objects")
    devices = {}
    for identity, base in DEVICES.items():
        change = overrides.get(identity, {})
        if not isinstance(change, dict) or change.keys() - {"weather", "timezone", "lines", "commute", "quiet_hours"}:
            raise ValueError(f"Invalid location fields for {identity}")
        device = {**base, **change}
        weather_place(device)
        commute_profile(device)
        if "quiet_hours" in device:
            quiet = device["quiet_hours"]
            if not isinstance(quiet, dict) or type(quiet.get("enabled", True)) is not bool:
                raise ValueError(f"Invalid quiet hours for {identity}")
            clock_minutes(quiet.get("start"))
            clock_minutes(quiet.get("end"))
        lines = device["lines"]
        if (not isinstance(lines, list) or not 1 <= len(lines) <= 8
                or any(not isinstance(line, str) or not 1 <= len(line.strip()) <= 48 for line in lines)):
            raise ValueError(f"Pick one to eight TfL line names for {identity}")
        try:
            ZoneInfo(device["timezone"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"Invalid timezone for {identity}") from None
        devices[identity] = device
    return devices


def check_live(*displays):
    def ready():
        for display in displays:
            feed = display.inspect()[1]
            if not feed or feed["demo"]:
                return False
            if not all(feed[key]["status"] == "ok" and feed[key]["data"]
                       and (utcnow() - timestamp(feed[key]["fetched_at"])).total_seconds() < 120
                       for key in ("weather", "tfl")):
                return False
            if display.settings.devices[display.identity].get("commute"):
                commute = feed.get("commute") or {}
                if commute.get("status") != "ok":
                    return False
        return True

    try:
        wait_until(ready, *displays, seconds=40)
    except RuntimeError:
        for display in displays:
            feed = display.inspect()[1] or {}
            print(f"{display.identity}: " + ", ".join(
                f"{key} {feed.get(key, {}).get('status', 'missing')} "
                f"({feed.get(key, {}).get('reason') or 'no source error'})" for key in ("weather", "tfl")),
                file=sys.stderr)
        raise
    for display in displays:
        feed = display.inspect()[1]
        weather, tfl = feed["weather"], feed["tfl"]
        assert weather["observed_at"]
        assert feed["tfl_kind"] == "line_status"
        groups = [tfl_group(line["status"]) for line in tfl["data"]]
        assert groups == sorted(groups)
        print(f"{display.identity}: Open-Meteo {weather['data']['temperature_c']:g} °C "
              f"(model {weather['observed_at']}, fetched {weather['fetched_at']}); "
              f"TfL {groups.count(0)} affected, {groups.count(1)} good, {groups.count(2)} unknown "
              f"(fetched {tfl['fetched_at']})", flush=True)
        if feed.get("commute"):
            value = feed["commute"]
            print(f"{display.identity}: TfL arrivals at {value['station']} {value['direction']}, "
                  f"{len(value['data'])} predictions (fetched {value['fetched_at']})", flush=True)


def wait_until(condition, *displays, seconds=20):
    end = monotonic() + seconds
    while monotonic() < end:
        for display in displays:
            display.tick()
        if condition():
            return
        sleep(0.05)
    raise RuntimeError("timed out waiting for the expected demo state")


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def verify(settings, root, passwords, restart, live=False):
    def device(name):
        return Display(settings, name, passwords[name], root / (name + ".json"))

    a, b = device("display-a"), device("display-b")
    a.start()
    b.start()
    try:
        wait_until(lambda: a.online and b.online, a, b)
        if live:
            check_live(a, b)
        else:
            wait_until(lambda: all(d.inspect()[1] and d.inspect()[1]["demo"] for d in (a, b)), a, b)
        spoofed = {"schema_version": 1, "request_id": str(uuid4()), "operation": "note.create",
                   "device_id": "display-b", "board_id": settings.board, "body": "Wrong publisher"}
        publish(a.client, settings.device_topic("display-b", "requests"), spoofed).wait_for_publish(3)
        invalid = {**spoofed, "request_id": str(uuid4()), "body": "Wrong device scope"}
        publish(a.client, a.reqs, invalid).wait_for_publish(3)
        command = a.submit("note.create", body="Home by seven")

        def notes(display):
            return (display.inspect()[0] or {}).get("notes", [])

        wait_until(lambda: len(notes(b)) == 1 and not a.inspect()[2], a, b)
        assert notes(b)[0]["body"] == "Home by seven"
        assert len(notes(a)) == 1 and notes(a)[0]["author_id"] == "person-a"
        note_id = notes(b)[0]["note_id"]
        print("Display B received: Home by seven", flush=True)
        b.submit("note.seen", note_id=note_id)
        wait_until(lambda: notes(a) and notes(a)[0]["seen_at"]["person-b"] and not b.inspect()[2], a, b)
        assert notes(a)[0]["seen_at"]["person-a"] is None
        print("Display A shows Seen by B, with the note still pinned", flush=True)

        a.stop()
        b.stop()
        offline = b.submit("note.create", body="See you later")
        b = device("display-b")
        assert b.inspect()[2] == [offline]
        assert len(notes(b)) == 1
        restart()
        a.start()
        b.start()
        a.queue(command)
        wait_until(lambda: len(notes(a)) == len(notes(b)) == 2 and not a.inspect()[2] and not b.inspect()[2], a, b)
        assert sum(n["note_id"] == note_id and n["seen_at"]["person-b"] is not None for n in notes(a)) == 1
        assert sum(n["body"] == command["body"] for n in notes(b)) == 1
        print("Bridge restarted and devices reconnected: one original note, Seen persisted, offline note delivered",
              flush=True)

        note = next(n for n in notes(a) if n["note_id"] == note_id)
        a.submit("note.archive", note_id=note_id, expected_revision=note["revision"])
        wait_until(lambda: len(notes(b)) == 1 and not a.inspect()[2], a, b)
        a.queue(command)
        wait_until(lambda: not a.inspect()[2], a, b)
        assert all(len(notes(d)) == 1 and notes(d)[0]["body"] == "See you later" for d in (a, b))
        print("Archived note stayed archived after a delayed retry", flush=True)

        def routine(display, key):
            return (display.inspect()[0] or {}).get(key, [])

        availability = a.submit("status.set", minutes=60)
        wait_until(lambda: len(routine(b, "updates")) == 1 and not a.inspect()[2], a, b)
        update = routine(b, "updates")[0]
        assert update["body"] == "Free to talk" and update["expires_at"] > update["created_at"]
        b.submit("note.seen", note_id=update["note_id"])
        wait_until(lambda: routine(a, "updates")[0]["seen_at"]["person-b"] and not b.inspect()[2], a, b)
        a.queue(availability)
        wait_until(lambda: not a.inspect()[2], a, b)
        assert routine(b, "updates")[0]["note_id"] == update["note_id"]

        reminder = b.submit("reminder.create", body="Put the kettle on", delay_minutes=5, target="both")
        a.submit("reminder.create", body="Pick up the parcel", delay_minutes=15, target="partner")
        wait_until(lambda: len(routine(a, "reminders")) == len(routine(b, "reminders")) == 2
                   and not a.inspect()[2] and not b.inspect()[2], a, b)
        assert {item["recipient"] for item in routine(b, "reminders")} == {"both", "person-b"}
        a.stop()
        b.stop()
        restart()
        a, b = device("display-a"), device("display-b")
        b.queue(reminder)
        a.start()
        b.start()
        wait_until(lambda: a.online and b.online and not b.inspect()[2], a, b)
        assert routine(a, "updates")[0]["seen_at"]["person-b"]
        assert len(routine(b, "reminders")) == 2
        print("Free to talk, Seen and two targeted reminders survived restart and request retry", flush=True)

        from io import BytesIO
        from PIL import Image
        from services.together.photos import CHUNK_SIZE, prepare_photo
        from services.together.store import Board

        upload = BytesIO()
        # Deterministic image content large enough to exercise multiple chunks.
        Image.effect_noise((440, 440), 32).convert("RGB").save(upload, "PNG")
        photo = prepare_photo(upload.getvalue())
        assert len(photo.data) > CHUNK_SIZE
        board = Board(root / "board.sqlite3", settings.board, (a.person, b.person))
        req = {"schema_version": 1, "board_id": settings.board, "device_id": "discord-person-a",
               "request_id": str(uuid4()), "operation": "note.create", "body": "A photo for you"}
        pinned = board.apply(req, "discord-person-a", "person-a", photo=photo)
        assert pinned["status"] == "accepted"
        wait_until(lambda: any(n["note_id"] == pinned["note_id"] for n in notes(b)), a, b)
        note = next(n for n in notes(b) if n["note_id"] == pinned["note_id"])
        b.open_photo(note)
        wait_until(lambda: b.photo_status()[1] is not None, a, b)
        assert b.photo_status()[1].read_bytes() == photo.data
        b.stop()
        b.close_photo()
        b.open_photo(note)
        assert b.photo_status()[0] == "Ready"
        b.start()
        b.submit("note.seen", note_id=note["note_id"])
        wait_until(lambda: next(n for n in notes(a) if n["note_id"] == pinned["note_id"])
                   ["seen_at"]["person-b"], a, b)
        print("Discord-style photo pin arrived in chunks, opened from cache offline and recorded Seen", flush=True)
    finally:
        a.stop()
        b.stop()


def available_port(host):
    with socket.socket() as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def phone_address(value):
    if value != "auto":
        return private_ipv4(value)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        # Resolve the default local address through the routing table without sending a packet.
        sock.connect(("192.0.2.1", 9))
        return private_ipv4(sock.getsockname()[0])


def launch(root, devices, *, verify_only=False, verify_live=False, fixtures=False, feed_dir=None,
           phone_host=None, wifi=None):
    port = available_port("127.0.0.1")
    config = {"host": "127.0.0.1", "port": port, "board": "shared-board", "devices": devices, "tls": False}
    settings = Settings(**config)
    passwords = {name: secrets.token_urlsafe(24) for name in ("bridge", *devices)}
    (root / "settings.json").write_text(json.dumps(config), encoding="utf-8")
    (root / "credentials.json").write_text(json.dumps(passwords), encoding="utf-8")

    phone_args, phone_urls = (), {}
    if phone_host:
        phone_port = available_port(phone_host)
        tokens = {device: secrets.token_urlsafe(18) for device in settings.devices}
        phone_config = root / "phone.local.json"
        phone_config.write_text(json.dumps({"bind": phone_host, "port": phone_port, "tokens": tokens}),
                                encoding="utf-8")
        phone_args = ("--phone-config", phone_config)
        phone_urls = {device: f"http://{phone_host}:{phone_port}/send/{token}"
                      for device, token in tokens.items()}

    def child(module, *args, **variables):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **variables)
        return subprocess.Popen([sys.executable, "-m", module, *map(str, args)], env=env)

    broker = child("tools.demo", "--broker", root)
    bridge = None
    windows = []

    def restart():
        nonlocal bridge
        stop(bridge)
        if feed_dir:
            source = ("--feed-dir", feed_dir)
        else:
            source = ("--briefing-demo",) if fixtures else ("--live-briefing",)
        bridge = child("services.together.bridge", "--config", root / "settings.json",
                       "--db", root / "board.sqlite3", *source, *phone_args,
                       TOGETHER_MQTT_PASSWORD=passwords["bridge"])

    try:
        wait_until((root / "broker-ready").exists, seconds=10)
        restart()
        if verify_only or verify_live:
            verify(settings, root, passwords, restart, live=verify_live)
        else:
            windows = [child("tools.demo_window", root, device,
                             TOGETHER_PHONE_URL=phone_urls.get(device, ""),
                             TOGETHER_WIFI_JOIN=(wifi or {}).get(device, ""))
                       for device in settings.devices]
            marker = root / "restart"
            while any(process.poll() is None for process in windows):
                if marker.exists():
                    marker.unlink()
                    restart()
                if bridge.poll() is not None:
                    raise RuntimeError("bridge exited unexpectedly")
                sleep(0.2)
            if any(process.returncode != 0 for process in windows):
                raise RuntimeError("a display window exited unexpectedly")
    finally:
        for window in windows:
            stop(window)
        stop(bridge)
        stop(broker)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--verify", action="store_true", help="run the headless board check with offline fixtures")
    checks.add_argument("--verify-live", action="store_true", help="verify real weather, TfL and the board over MQTT")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--fixtures", action="store_true", help="use the labelled offline briefing fixtures")
    sources.add_argument("--feed-dir", type=Path, help="read an existing Discord-Debrief export directory")
    parser.add_argument("--locations", type=Path, help="private weather and TfL settings for each window")
    parser.add_argument("--phone-access", metavar="LAN_IP", nargs="?", const="auto",
                        help="enable the phone note form on the detected or specified private IPv4 address")
    parser.add_argument("--wifi-qr", type=Path, help="private Wi-Fi settings for the phone join codes")
    parser.add_argument("--scratch", type=Path, help="parent directory for isolated demo state")
    parser.add_argument("--broker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.broker:
        from .demo_broker import serve
        logging.basicConfig(level=logging.ERROR)
        settings = Settings(**json.loads((args.broker / "settings.json").read_text(encoding="utf-8")))
        passwords = json.loads((args.broker / "credentials.json").read_text(encoding="utf-8"))
        asyncio.run(serve(settings, passwords, args.broker / "broker-ready"))
        return
    if (args.verify and args.feed_dir) or (args.verify_live and (args.fixtures or args.feed_dir)):
        parser.error("--verify uses fixtures; --verify-live uses direct provider requests")
    try:
        devices = configured_devices(args.locations)
        host = phone_address(args.phone_access) if args.phone_access else None
        wifi = wifi_codes(args.wifi_qr, devices)
        if host or wifi:
            import qrcode  # Check the optional GUI dependency before starting child processes.
    except ModuleNotFoundError:
        parser.error("install the updated requirements-demo.txt to use QR codes")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.feed_dir and not args.feed_dir.is_dir():
        parser.error("--feed-dir must be an existing export directory")
    if args.scratch:
        args.scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="together-demo-", dir=args.scratch) as root:
        launch(Path(root), devices, verify_only=args.verify, verify_live=args.verify_live,
               fixtures=args.fixtures or args.verify, feed_dir=args.feed_dir, phone_host=host, wifi=wifi)


if __name__ == "__main__":
    main()
