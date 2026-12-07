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

from services.together.display import Display
from services.together.mqtt import Settings, publish

DEVICES = {
    "display-a": {"person": "person-a", "location": "location-a", "name": "Display A",
                  "timezone": "Europe/London", "lines": ["Central", "Victoria"]},
    "display-b": {"person": "person-b", "location": "location-b", "name": "Display B",
                  "timezone": "Europe/London", "lines": ["Jubilee", "Northern"]},
}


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


def verify(settings, root, passwords, restart):
    def device(name):
        return Display(settings, name, passwords[name], root / (name + ".json"))

    a, b = device("display-a"), device("display-b")
    a.start()
    b.start()
    try:
        wait_until(lambda: a.online and b.online, a, b)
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


def launch(root, verify_only):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = {"host": "127.0.0.1", "port": port, "board": "shared-board", "devices": DEVICES, "tls": False}
    settings = Settings(**config)
    passwords = {name: secrets.token_urlsafe(24) for name in ("bridge", *DEVICES)}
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
        bridge = child("services.together.bridge", "--config", root / "settings.json",
                       "--db", root / "board.sqlite3", "--briefing-demo", password=passwords["bridge"])

    try:
        wait_until((root / "broker-ready").exists, seconds=10)
        restart()
        if verify_only:
            verify(settings, root, passwords, restart)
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
    parser.add_argument("--verify", action="store_true", help="run end-to-end assertions without opening windows")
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
    if args.scratch:
        args.scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="together-demo-", dir=args.scratch) as root:
        launch(Path(root), args.verify)


if __name__ == "__main__":
    main()
