"""Build a signed manifest for an immutable Together Display firmware asset."""
import argparse
import base64
import hashlib
import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

SLOT_SIZE = 0x640000
TARGET = "guition-4848s040"


def release_payload(image, sequence, url):
    if not 1 <= sequence <= 2**31 - 1:
        raise ValueError("Release sequence must be a positive 31-bit integer.")
    if not 1024 <= len(image) <= SLOT_SIZE or image[0] != 0xE9:
        raise ValueError("Expected an ESP32 application image that fits in its OTA slot.")
    uri = urlsplit(url)
    if uri.scheme != "https" or not uri.hostname or uri.username or uri.fragment or len(url) > 512:
        raise ValueError("Firmware URL must be an HTTPS URL.")
    return json.dumps({"schema": 1, "target": TARGET, "sequence": sequence,
                       "size": len(image), "sha256": hashlib.sha256(image).hexdigest(), "url": url},
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def signed_manifest(image, sequence, url, key):
    body = release_payload(image, sequence, url)
    signature = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)], input=body,
                               capture_output=True, check=True).stdout
    if not 64 <= len(signature) <= 75 or signature[0] != 0x30:
        raise ValueError("Use an ECDSA P-256 signing key.")
    return json.dumps({"payload": base64.b64encode(body).decode("ascii"),
                       "signature": base64.b64encode(signature).decode("ascii")},
                      separators=(",", ":")).encode("ascii") + b"\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--sequence", type=int, required=True)
    cli.add_argument("--url", required=True)
    cli.add_argument("--firmware", type=Path, required=True)
    cli.add_argument("--key", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    args.out.write_bytes(signed_manifest(args.firmware.read_bytes(), args.sequence, args.url, args.key))


if __name__ == "__main__":
    main()
