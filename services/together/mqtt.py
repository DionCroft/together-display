"""MQTT 3.1.1 connection and versioned topic names."""
import ssl
from dataclasses import dataclass

from paho.mqtt import client as mqtt

from .protocol import PREFIX, encode, topic_id


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    board: str
    devices: dict
    tls: bool = True
    ca: str | None = None

    def __post_init__(self):
        if (not topic_id(self.board) or len(self.devices) != 2
                or len({d["person"] for d in self.devices.values()}) != 2
                or len({d["location"] for d in self.devices.values()}) != 2
                or any(not topic_id(x) or x == "bridge" for x in self.devices)
                or any(not topic_id(d[key]) for d in self.devices.values()
                       for key in ("person", "location"))):
            raise ValueError("configure two distinct devices, participants and locations with valid topic IDs")
        if not self.tls and self.host != "127.0.0.1":
            raise ValueError("plaintext demo MQTT requires 127.0.0.1")

    @property
    def board_topic(self):
        return f"{PREFIX}/boards/{self.board}/snapshot"

    @property
    def bridge_status(self):
        return f"{PREFIX}/boards/{self.board}/availability"

    @staticmethod
    def device_topic(device, name):
        return f"{PREFIX}/devices/{device}/{name}"

    @staticmethod
    def feed_topic(location):
        return f"{PREFIX}/feeds/{location}/snapshot"


def connect(settings, identity, password, availability, on_connect, on_message, on_disconnect=None):
    if not password:
        raise ValueError("MQTT password is required")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, identity, protocol=mqtt.MQTTv311)
    client.username_pw_set(identity, password)
    if settings.tls:
        client.tls_set_context(ssl.create_default_context(cafile=settings.ca))
    client.will_set(availability, encode({"schema_version": 1, "online": False}), qos=1, retain=True)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.max_inflight_messages_set(8)
    client.max_queued_messages_set(24)
    client.on_connect, client.on_message, client.on_disconnect = on_connect, on_message, on_disconnect
    client.connect_async(settings.host, settings.port, keepalive=15)
    client.loop_start()
    return client


def publish(client, topic, message, retain=False):
    return client.publish(topic, encode(message), qos=1, retain=retain)


def close(client, availability):
    if client.is_connected():
        try:
            publish(client, availability, {"schema_version": 1, "online": False}, True).wait_for_publish(1)
        except (RuntimeError, ValueError):
            pass
    client.disconnect()
    client.loop_stop()
