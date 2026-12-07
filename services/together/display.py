"""Simulator device with persistent board cache and FIFO request outbox."""
import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from .mqtt import close, connect, publish
from .protocol import MAX_OUTBOX, MAX_SNAPSHOT, decode, encode, validate_request


class Display:
    def __init__(self, settings, identity, password, path):
        self.settings, self.identity, self.password, self.path = settings, identity, password, Path(path)
        device = settings.devices[identity]
        self.person = device["person"]
        self.results = settings.device_topic(identity, "results")
        self.reqs = settings.device_topic(identity, "requests")
        self.presence = settings.device_topic(identity, "availability")
        self.feed = settings.feed_topic(device["location"])
        self.lock = Lock()
        self.client = None
        self.last_heartbeat = float("-inf")
        self.next_send = 0
        self.delay = 1
        self.notice = ""
        self.last_sent = None
        self.state = {"snapshot": None, "feed": None, "outbox": []}
        if self.path.exists():
            if self.path.stat().st_size > 49152:
                raise ValueError("display state exceeds its storage limit")
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if (saved.get("identity") != identity or saved.get("board") != settings.board
                    or len(saved["outbox"]) > MAX_OUTBOX):
                raise ValueError("display state does not match provisioning")
            self.state.update(saved)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".new")
        temporary.write_bytes(encode({**self.state, "identity": self.identity, "board": self.settings.board}))
        temporary.replace(self.path)

    def start(self):
        self.client = connect(self.settings, self.identity, self.password, self.presence,
                              self.connected, self.received, self.disconnected)

    def stop(self):
        if self.client:
            close(self.client, self.presence)
            self.client = None
        self.last_heartbeat = float("-inf")

    def connected(self, client, _context, _flags, reason, _properties):
        if reason.is_failure:
            return
        for topic in (self.results, self.settings.board_topic, self.settings.bridge_status, self.feed):
            client.subscribe(topic, qos=1)
        publish(client, self.presence, {"schema_version": 1, "online": True}, True)

    def disconnected(self, _client, _context, _flags, _reason, _properties):
        self.last_heartbeat = float("-inf")

    def received(self, _client, _context, message):
        try:
            value = decode(message.payload, MAX_SNAPSHOT)
            if value.get("schema_version") != 1:
                return
            with self.lock:
                self._receive(message.topic, value)
        except OSError:
            self.notice = "Could not save display state"
        except (ValueError, KeyError, TypeError, RecursionError):
            return

    def _receive(self, topic, value):
        if topic == self.settings.bridge_status:
            if value.get("online") and abs((datetime.now(timezone.utc) -
                                           datetime.fromisoformat(value["at"])).total_seconds()) < 20:
                self.last_heartbeat = monotonic()
            else:
                self.last_heartbeat = float("-inf")
        elif topic == self.settings.board_topic and value["board_id"] == self.settings.board:
            previous = self.state["snapshot"]
            if previous is None or value["revision"] > previous["revision"]:
                self.state["snapshot"] = value
                self.save()
        elif topic == self.feed and value != self.state["feed"]:
            self.state["feed"] = value
            self.save()
        elif topic == self.results:
            if value["status"] not in ("accepted", "rejected"):
                return
            outbox = self.state["outbox"]
            if outbox and outbox[0]["request_id"] == value["request_id"]:
                self.notice = ("Server accepted" if value["status"] == "accepted"
                               else f"Failed: {value['error']}")
                completed = outbox.pop(0)
                try:
                    self.save()
                except OSError:
                    outbox.insert(0, completed)
                    raise
                self.delay, self.next_send = 1, 0

    @property
    def online(self):
        return bool(self.client and self.client.is_connected() and monotonic() - self.last_heartbeat < 16)

    def submit(self, operation, **data):
        command = {"schema_version": 1, "request_id": str(uuid4()), "device_id": self.identity,
                   "board_id": self.settings.board, "operation": operation, **data}
        self.queue(command)
        return command

    def queue(self, command):
        error = validate_request(command, self.identity, self.settings.board)
        if error:
            raise ValueError(error)
        with self.lock:
            if len(self.state["outbox"]) >= MAX_OUTBOX:
                raise ValueError("Offline queue full")
            self.state["outbox"].append(command)
            try:
                self.save()
            except OSError:
                self.state["outbox"].pop()
                raise
            self.notice = "Queued for server"

    def tick(self):
        with self.lock:
            outbox = self.state["outbox"]
            if self.online and outbox and monotonic() >= self.next_send:
                publish(self.client, self.reqs, outbox[0])
                self.last_sent = outbox[0]
                self.next_send = monotonic() + self.delay
                self.delay = min(16, self.delay * 2)

    def inspect(self):
        with self.lock:
            return self.state["snapshot"], self.state["feed"], list(self.state["outbox"]), self.notice
