import asyncio
import base64
import io
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from PIL import Image

from services.together.bridge import Bridge
from services.together.discord_adapter import run
from services.together.mqtt import Settings
from services.together.photos import MAX_EDGE, MAX_PHOTO, prepare_photo
from tools.demo import DEVICES
from tools.make_ota import release_payload, signed_manifest


def sample_photo():
    result = io.BytesIO()
    photo = Image.new("RGB", (672, 343), "#ab5c57")
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "Remove metadata from output"
    photo.save(result, "JPEG", exif=exif)
    return result.getvalue()


class PhotoTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=os.environ.get("TOGETHER_TEST_SCRATCH"))
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.bridge = Bridge(Settings("127.0.0.1", 1883, "shared-board", DEVICES, tls=False),
                             self.path / "board.sqlite3")

    def test_photo_orients_resizes_and_strips_metadata(self):
        photo = prepare_photo(sample_photo())
        self.assertLessEqual(max(photo.width, photo.height), MAX_EDGE)
        self.assertLess(photo.width, photo.height)
        self.assertLessEqual(len(photo.data), MAX_PHOTO)
        with Image.open(io.BytesIO(photo.data)) as normalized:
            self.assertEqual(normalized.size, (photo.width, photo.height))
            self.assertEqual(dict(normalized.getexif()), {})
            self.assertFalse(normalized.info.get("progressive"))
        with self.assertRaises(ValueError):
            prepare_photo(b"not an image")

    def test_discord_attachment_pins_once_and_is_restricted(self):
        import discord

        config = self.path / "discord.json"
        config.write_text(json.dumps({"guild_id": 100, "channel_id": 200, "users": {"300": "person-a"}}),
                          encoding="utf-8")
        payload = sample_photo()
        attachment = SimpleNamespace(size=len(payload), read=AsyncMock(return_value=payload))

        def simulate(client, token, **_options):
            tree = client._connection._command_tree
            command = tree.get_command("together-photo", guild=discord.Object(id=100))
            self.assertIsNotNone(command)
            stranger = SimpleNamespace(guild_id=100, channel_id=201, user=SimpleNamespace(id=300),
                                       id=1000, response=SimpleNamespace(send_message=AsyncMock()))
            asyncio.run(command.callback(stranger, attachment, "Bad scope"))
            attachment.read.assert_not_awaited()
            owner = SimpleNamespace(guild_id=100, channel_id=200, user=SimpleNamespace(id=300),
                                    id=1001, response=SimpleNamespace(defer=AsyncMock()),
                                    followup=SimpleNamespace(send=AsyncMock()))
            for _ in range(2):
                asyncio.run(command.callback(owner, attachment, "A photo"))
            self.assertIn("Accepted", owner.followup.send.await_args.args[0])

        with patch.dict(os.environ, {"TOGETHER_DISCORD_TOKEN": "test-only"}), patch.object(discord.Client, "run", simulate):
            run(self.bridge, config)
        notes = self.bridge.board.snapshot()["notes"]
        self.assertEqual(len(notes), 1)
        pin = notes[0]
        self.assertEqual(pin["body"], "A photo")
        self.assertTrue(self.bridge.board.photo_chunk(pin["note_id"], 0))
        request = {"schema_version": 1, "board_id": "shared-board", "device_id": "display-a",
                   "request_id": str(uuid4()), "operation": "note.archive",
                   "note_id": pin["note_id"], "expected_revision": pin["revision"]}
        self.assertEqual(self.bridge.board.apply(request, "display-a", "person-a")["status"], "accepted")
        self.assertIsNone(self.bridge.board.photo_chunk(pin["note_id"], 0))


class ReleaseTest(unittest.TestCase):
    def test_https_and_firmware_shape(self):
        image = b"\xe9" + bytes(2047)
        for args in ((image, 0, "https://release.local/file"),
                     (image, 1, "http://release.local/file"),
                     (bytes(2048), 1, "https://release.local/file")):
            with self.assertRaises(ValueError):
                release_payload(*args)

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL unavailable")
    def test_signed_manifest_detects_modified_release(self):
        image = b"\xe9" + bytes(2047)
        with TemporaryDirectory(dir=os.environ.get("TOGETHER_TEST_SCRATCH")) as temp:
            key = Path(temp) / "sign.pem"
            pub = Path(temp) / "verify.pem"
            signature = Path(temp) / "signature"
            subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                            "ec_paramgen_curve:P-256", "-out", str(key)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout", "-out", str(pub)],
                           check=True, capture_output=True)
            envelope = json.loads(signed_manifest(image, 7, "https://release.local/firmware.bin", key))
            body = base64.b64decode(envelope["payload"])
            signature.write_bytes(base64.b64decode(envelope["signature"]))
            verify = ["openssl", "dgst", "-sha256", "-verify", str(pub), "-signature", str(signature)]
            self.assertEqual(subprocess.run(verify, input=body, capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(verify, input=body.replace(b"7", b"8", 1),
                                              capture_output=True).returncode, 0)
