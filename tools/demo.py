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

from services.together.briefing import timestamp
from services.together.display import Display
from services.together.live_briefing import weather_place
from services.together.mqtt import Settings, publish
from services.together.protocol import utcnow

LONDON = {"name": "Central London", "latitude": 51.5072, "longitude": -0.1276}
DEVICES = {
    "display-a": {"person": "person-a", "location": "location-a", "name": "Display A",
                  "timezone": "Europe/London", "lines": ["Central", "Victoria"], "weather": LONDON},
    "display-b": {"person": "person-b", "location": "location-b", "name": "Display B",
                  "timezone": "Europe/London", "lines": ["Jubilee", "Northern"], "weather": LONDON},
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
        if not isinstance(change, dict) or change.keys() - {"weather", "timezone", "lines"}:
            raise ValueError(f"Invalid location fields for {identity}")
        device = {**base, **change}
        weather_place(device)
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
        lines = ", ".join(f"{line['line']} {line['status']}" for line in tfl["data"])
        print(f"{display.identity}: Open-Meteo {weather['data']['temperature_c']:g} °C "
              f"(model {weather['observed_at']}, fetched {weather['fetched_at']}); "
              f"TfL {lines} (fetched {tfl['fetched_at']})", flush=True)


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
    finally:
        a.stop()
        b.stop()


def launch(root, devices, *, verify_only=False, verify_live=False, fixtures=False, feed_dir=None):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = {"host": "127.0.0.1", "port": port, "board": "shared-board", "devices": devices, "tls": False}
    settings = Settings(**config)
    passwords = {name: secrets.token_urlsafe(24) for name in ("bridge", *devices)}
    (root / "settings.json").write_text(json.dumps(config), encoding="utf-8")
    (root / "credentials.json").write_text(json.dumps(passwords), encoding="utf-8")

    def child(module, *args, password=None):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        if password is not None:
            env["TOGETHER_MQTT_PASSWORD"] = password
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
                       "--db", root / "board.sqlite3", *source, password=passwords["bridge"])

    try:
        wait_until((root / "broker-ready").exists, seconds=10)
        restart()
        if verify_only or verify_live:
            verify(settings, root, passwords, restart, live=verify_live)
        else:
            windows = [child("tools.demo_window", root, device) for device in settings.devices]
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
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.feed_dir and not args.feed_dir.is_dir():
        parser.error("--feed-dir must be an existing export directory")
    if args.scratch:
        args.scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="together-demo-", dir=args.scratch) as root:
        launch(Path(root), devices, verify_only=args.verify, verify_live=args.verify_live,
               fixtures=args.fixtures or args.verify, feed_dir=args.feed_dir)


if __name__ == "__main__":
    main()
