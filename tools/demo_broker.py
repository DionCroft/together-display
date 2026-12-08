"""Credential and topic isolation for the loopback-only demo broker."""
import asyncio
import hmac
from dataclasses import dataclass, field

from amqtt.broker import Broker
from amqtt.contexts import Action
from amqtt.plugins.base import BaseAuthPlugin, BaseTopicPlugin

from services.together.mqtt import Settings


class DemoAccess(BaseAuthPlugin, BaseTopicPlugin):
    @dataclass
    class Config:
        passwords: dict[str, str] = field(default_factory=dict)
        reads: dict[str, list[str]] = field(default_factory=dict)
        writes: dict[str, list[str]] = field(default_factory=dict)
        wills: dict[str, str] = field(default_factory=dict)

    async def authenticate(self, *, session):
        user = session.username
        password = self.config.passwords.get(user)
        return bool(password and user == session.client_id
                    and session.clean_session
                    and hmac.compare_digest(password.encode(), (session.password or "").encode())
                    and (not session.will_flag or session.will_topic == self.config.wills[user]))

    async def topic_filtering(self, *, session, topic, action):
        acl = self.config.writes if action == Action.PUBLISH else self.config.reads
        return topic in acl.get(session.username, ())


class DemoBroker(Broker):
    async def _topic_filtering(self, session, topic, action):
        # Subscriptions are exact-match and checked against the same ACL. Avoid an
        # async plugin dispatch while aMQTT iterates its live subscriber table.
        if action == Action.RECEIVE:
            return topic in self.demo_reads.get(session.username, ())
        return await super()._topic_filtering(session, topic, action)

    async def _publish_retained_messages_for_subscription(self, subscription, session):
        topic, _qos = subscription
        # Clean sessions receive retained data after an authorized SUBSCRIBE.
        # aMQTT also attempts a reconnect sweep over all known topics; skip it
        # when the session has no subscription, without yielding mid-sweep.
        if (topic in self.demo_reads.get(session.username, ()) and
                any(target is session for target, _ in self.subscriptions.get(topic, ()))):
            await super()._publish_retained_messages_for_subscription(subscription, session)


async def serve(settings: Settings, passwords, ready):
    reads = {"bridge": []}
    writes = {"bridge": [settings.board_topic, settings.bridge_status]}
    wills = {"bridge": settings.bridge_status}
    for device, config in settings.devices.items():
        request, result, presence = (settings.device_topic(device, n)
                                     for n in ("requests", "results", "availability"))
        feed = settings.feed_topic(config["location"])
        media, chunk = (settings.device_topic(device, n) for n in ("photo-request", "photo-chunk"))
        reads[device] = [settings.board_topic, settings.bridge_status, result, feed, chunk]
        reads["bridge"] += [request, presence, media]
        writes[device] = [request, presence, media]
        writes["bridge"] += [result, feed, chunk]
        wills[device] = presence
    broker = DemoBroker({"listeners": {"default": {"type": "tcp",
                                              "bind": f"127.0.0.1:{settings.port}",
                                              "max_connections": 12}},
                     "plugins": {"tools.demo_broker.DemoAccess": {
                         "passwords": passwords, "reads": reads, "writes": writes, "wills": wills}}})
    broker.demo_reads = reads
    await broker.start()
    ready.touch()
    try:
        await asyncio.Event().wait()
    finally:
        await broker.shutdown()
