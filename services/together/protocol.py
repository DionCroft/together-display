"""Version 1 wire limits and request validation."""
import json
import re
from datetime import datetime, timezone
from uuid import UUID

PREFIX = "together/v1"
MAX_REQUEST = 2048
MAX_SNAPSHOT = 16384
MAX_NOTES = 12
MAX_OUTBOX = 8
MAX_CHARS = 160
MAX_BYTES = 640


def utcnow():
    return datetime.now(timezone.utc)


def stamp(value=None):
    return (value or utcnow()).astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def topic_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", value) is not None


def uuid_id(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).version == 4
    except ValueError:
        return False


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def decode(payload, limit):
    if not 0 < len(payload) <= limit:
        raise ValueError("invalid message size")
    value = json.loads(payload.decode("utf-8"), object_pairs_hook=_object)
    if not isinstance(value, dict):
        raise ValueError("expected object")
    return value


def validate_body(body):
    if not isinstance(body, str) or not body.strip() or len(body) > MAX_CHARS:
        return False
    try:
        return len(body.encode("utf-8")) <= MAX_BYTES and all(
            char == "\n" or char.isprintable() for char in body
        )
    except UnicodeError:
        return False


def validate_request(req, device, board):
    if type(req.get("schema_version")) is not int or req["schema_version"] != 1:
        return "unsupported_schema"
    if req.get("device_id") != device or req.get("board_id") != board:
        return "wrong_scope"
    if not uuid_id(req.get("request_id")):
        return "invalid_request_id"
    fields = {"schema_version", "request_id", "device_id", "board_id", "operation"}
    operation = req.get("operation")
    if operation == "note.create":
        if req.keys() == fields | {"body"} and validate_body(req["body"]):
            return None
    if operation == "note.seen":
        if req.keys() == fields | {"note_id"} and uuid_id(req["note_id"]):
            return None
    if operation == "note.archive":
        if (req.keys() == fields | {"note_id", "expected_revision"} and uuid_id(req["note_id"])
                and type(req["expected_revision"]) is int and 0 < req["expected_revision"] < 2**53):
            return None
    return "invalid_command"


def result(request_id, *, revision=None, note_id=None, error=None):
    data = {"schema_version": 1, "request_id": request_id,
            "status": "rejected" if error else "accepted"}
    if error:
        data["error"] = error
    else:
        data.update(board_revision=revision, note_id=note_id)
    return data
