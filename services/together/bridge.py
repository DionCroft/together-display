"""Persistent MQTT bridge process."""
import argparse
from base64 import b64encode
import json
import logging
import os
import sqlite3
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep

from .briefing import FeedPublisher
from .mqtt import Settings, close, connect, publish
from .photos import CHUNK_SIZE, MAX_PHOTO
from .protocol import MAX_REQUEST, decode, stamp, uuid_id
from .store import Board

LOG = logging.getLogger(__name__)


class Bridge:
    def __init__(self, settings, db):
        self.settings = settings
        db.parent.mkdir(parents=True, exist_ok=True)
        self.board = Board(db, settings.board, [d["person"] for d in settings.devices.values()])
        self.lock = Lock()
        self.request_topics = {settings.device_topic(d, "requests"): d for d in settings.devices}
        self.media_topics = {settings.device_topic(d, "photo-request"): d for d in settings.devices}
        self.client = None

    def start(self, password):
        self.client = connect(self.settings, "bridge", password, self.settings.bridge_status,
                              self.connected, self.received)

    def stop(self):
        close(self.client, self.settings.bridge_status)

    def connected(self, client, _context, _flags, reason, _properties):
        if reason.is_failure:
            LOG.warning("MQTT connection refused (%s)", reason)
            return
        for topic in (*self.request_topics, *self.media_topics):
            client.subscribe(topic, qos=1)
        self.send_state(client)

    def send_state(self, client=None):
        client = client or self.client
        if client is None or not client.is_connected():
            return
        with self.lock:
            publish(client, self.settings.board_topic, self.board.snapshot(), True)
            publish(client, self.settings.bridge_status,
                    {"schema_version": 1, "online": True, "at": stamp()}, True)

    def received(self, client, _context, msg):
        if msg.topic in self.media_topics and not msg.retain:
            self.send_photo_chunk(client, msg)
            return
        device = self.request_topics.get(msg.topic)
        if device is None or msg.retain:
            return
        try:
            command = decode(msg.payload, MAX_REQUEST)
        except (ValueError, RecursionError):
            LOG.warning("Discarded malformed or oversized request from %s", device)
            return
        if not uuid_id(command.get("request_id")):
            return
        try:
            reply = self.board.apply(command, device, self.settings.devices[device]["person"])
        except sqlite3.Error:
            LOG.exception("Board transaction failed for %s; request may be retried", device)
            return
        if reply["status"] == "accepted":
            self.send_state(client)
        publish(client, self.settings.device_topic(device, "results"), reply)


    def send_photo_chunk(self, client, msg):
        try:
            request = decode(msg.payload, 256)
        except (ValueError, RecursionError):
            return
        if request.keys() != {"note_id", "offset"} or not uuid_id(request["note_id"]):
            return
        offset = request["offset"]
        if type(offset) is not int or not 0 <= offset < MAX_PHOTO or offset % CHUNK_SIZE:
            return
        try:
            data = self.board.photo_chunk(request["note_id"], offset)
        except sqlite3.Error:
            return  # The requester retries after its own bounded timeout.
        topic = self.settings.device_topic(self.media_topics[msg.topic], "photo-chunk")
        publish(client, topic, {**request, "schema_version": 1, "data": b64encode(data).decode("ascii") if data else None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--feed-dir", type=Path, help="read Discord-Debrief source exports")
    sources.add_argument("--briefing-demo", action="store_true", help="publish labelled fixtures on loopback")
    sources.add_argument("--live-briefing", action="store_true", help="fetch live Open-Meteo and TfL data")
    parser.add_argument("--discord", type=Path, help="enable configured Discord command adapter")
    parser.add_argument("--phone-config", type=Path, help="private configuration for the LAN phone form")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = Settings(**json.loads(args.config.read_text(encoding="utf-8-sig")))
    if args.briefing_demo and settings.tls:
        parser.error("demo briefing requires loopback demo MQTT")
    password = os.environ.get("TOGETHER_MQTT_PASSWORD")
    if not password:
        parser.error("set TOGETHER_MQTT_PASSWORD for the bridge MQTT account")
    bridge = Bridge(settings, args.db)
    bridge.board.prune()
    live = None
    if args.live_briefing:
        from .live_briefing import LiveBriefing

        try:
            live = LiveBriefing(bridge.board, settings.devices.values())
        except ValueError as exc:
            parser.error(str(exc))
    phone = None
    if args.phone_config:
        from .phone import PhoneServer

        try:
            phone = PhoneServer(bridge, json.loads(args.phone_config.read_text(encoding="utf-8-sig")))
        except (ValueError, OSError) as exc:
            parser.error(f"Could not start the phone form: {exc}")
    bridge.start(password)
    try:
        if phone is not None:
            phone.start()
        feeds = FeedPublisher(bridge, args.feed_dir, args.briefing_demo, live=live)
        if args.discord:
            from .discord_adapter import run

            def discord_worker():
                try:
                    run(bridge, args.discord)
                except Exception as exc:
                    LOG.error("Discord adapter stopped (%s); board service continues", type(exc).__name__)

            Thread(target=discord_worker, name="discord", daemon=True).start()
        prune_at = monotonic() + 3600
        while True:
            bridge.board.expire()
            bridge.send_state()
            feeds.poll()
            if monotonic() >= prune_at:
                bridge.board.prune()
                prune_at = monotonic() + 3600
            sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        if phone is not None:
            phone.close()
        if live is not None:
            live.close()
        bridge.stop()


if __name__ == "__main__":
    main()
