"""Canonical board state. Publish only after this transaction commits."""
import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta
from uuid import uuid4

from .photos import CHUNK_SIZE, MAX_EDGE, MAX_PHOTO
from .protocol import (
    MAX_NOTES, MAX_REMINDERS, MAX_SNAPSHOT, encode, parse_utc, result, stamp, utcnow, validate_request,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS board (
    id TEXT PRIMARY KEY, revision INTEGER NOT NULL, changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    board TEXT NOT NULL REFERENCES board(id), id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL, author TEXT NOT NULL, body TEXT NOT NULL,
    created_at TEXT NOT NULL, archived_at TEXT
);
CREATE INDEX IF NOT EXISTS notes_current ON notes(board, archived_at, created_at);
CREATE TABLE IF NOT EXISTS seen (
    note TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    person TEXT NOT NULL, seen_at TEXT NOT NULL, PRIMARY KEY(note, person)
);
CREATE TABLE IF NOT EXISTS photos (
    note TEXT PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
    width INTEGER NOT NULL, height INTEGER NOT NULL, digest TEXT NOT NULL, content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    board TEXT NOT NULL, principal TEXT NOT NULL, request TEXT NOT NULL,
    digest TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(board, principal, request)
);
"""


class Board:
    def __init__(self, path, board_id, participants):
        self.path = path
        self.id = board_id
        self.participants = tuple(participants)
        with self.transaction() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            columns = {column["name"] for column in db.execute("PRAGMA table_info(notes)")}
            for name, definition in (("kind", "TEXT NOT NULL DEFAULT 'note'"), ("due_at", "TEXT"),
                                     ("expires_at", "TEXT"), ("recipient", "TEXT")):
                if name not in columns:
                    db.execute(f"ALTER TABLE notes ADD COLUMN {name} {definition}")
            db.execute("INSERT OR IGNORE INTO board VALUES (?, 0, ?)", (self.id, stamp()))

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def expire(self):
        now = stamp()
        with self.transaction() as db:
            expired = db.execute("UPDATE notes SET archived_at=?, revision=revision+1 "
                                 "WHERE board=? AND archived_at IS NULL AND expires_at<=?",
                                 (now, self.id, now)).rowcount
            if expired:
                self.bump(db, now)

    def prune(self):
        with self.transaction() as db:
            db.execute("DELETE FROM notes WHERE board=? AND archived_at<?",
                       (self.id, stamp(utcnow() - timedelta(days=30))))

    def snapshot(self, db=None):
        if db is None:
            with self.transaction() as reader:
                reader.execute("BEGIN")
                return self.snapshot(reader)
        board = db.execute("SELECT * FROM board WHERE id=?", (self.id,)).fetchone()
        groups = {"note": [], "status": [], "reminder": []}
        for row in db.execute("SELECT * FROM notes WHERE board=? AND archived_at IS NULL "
                              "ORDER BY created_at DESC, rowid DESC", (self.id,)):
            seen = dict.fromkeys(self.participants)
            seen.update((s["person"], s["seen_at"]) for s in db.execute(
                "SELECT person, seen_at FROM seen WHERE note=?", (row["id"],))
                        if s["person"] in seen)
            item = {"note_id": row["id"], "revision": row["revision"], "body": row["body"],
                    "author_id": row["author"], "created_at": row["created_at"],
                    "archived_at": None, "seen_at": seen}
            if row["kind"] != "note":
                item["expires_at"] = row["expires_at"]
            if row["kind"] == "reminder":
                item.update(due_at=row["due_at"], recipient=row["recipient"] or "both")
            if row["kind"] == "note":
                media = db.execute("SELECT width,height,digest,length(content) AS size FROM photos WHERE note=?",
                                   (row["id"],)).fetchone()
                if media:
                    item["photo"] = {"width": media["width"], "height": media["height"],
                                     "size": media["size"], "sha256": media["digest"]}
            groups[row["kind"]].append(item)
        return {"schema_version": 1, "board_id": self.id, "revision": board["revision"],
                "generated_at": board["changed_at"], "notes": groups["note"],
                "updates": groups["status"], "reminders": groups["reminder"]}

    def photo_chunk(self, note_id, offset):
        with self.transaction() as db:
            row = db.execute("SELECT substr(p.content, ?, ?) AS chunk FROM photos p "
                             "JOIN notes n ON p.note=n.id WHERE n.board=? AND n.id=? AND n.archived_at IS NULL",
                             (offset + 1, CHUNK_SIZE, self.id, note_id)).fetchone()
        return row["chunk"] if row and row["chunk"] else None

    def apply(self, req, principal, person, *, photo=None):
        request_id = req.get("request_id")
        error = validate_request(req, principal, self.id)
        if error or person not in self.participants:
            return result(request_id, error=error or "unknown_participant")
        signature = req
        if photo is not None:
            meta = photo.metadata()
            if (req["operation"] != "note.create" or not 0 < meta["size"] <= MAX_PHOTO
                    or not 0 < meta["width"] <= MAX_EDGE or not 0 < meta["height"] <= MAX_EDGE):
                return result(request_id, error="invalid_photo")
            signature = {**req, "photo": meta}
        digest = hashlib.sha256(encode(signature)).hexdigest()
        scope = (self.id, principal, request_id)
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT digest, result FROM receipts "
                                  "WHERE board=? AND principal=? AND request=?", scope).fetchone()
            if existing:
                if existing["digest"] != digest:
                    return result(request_id, error="request_id_reused")
                return json.loads(existing["result"])
            db.execute("SAVEPOINT operation")
            reply = self._apply(db, req, person)
            if photo is not None and reply["status"] == "accepted":
                db.execute("INSERT INTO photos VALUES (?,?,?,?,?)",
                           (reply["note_id"], photo.width, photo.height, meta["sha256"], photo.data))
            if reply["status"] == "accepted" and len(encode(self.snapshot(db))) > MAX_SNAPSHOT:
                db.execute("ROLLBACK TO operation")
                reply = result(request_id, error="snapshot_full")
            db.execute("RELEASE operation")
            db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?)",
                       (*scope, digest, encode(reply).decode("utf-8")))
            return reply

    def bump(self, db, now):
        db.execute("UPDATE board SET revision=revision+1, changed_at=? WHERE id=?", (now, self.id))
        return self.revision(db)

    def revision(self, db):
        return db.execute("SELECT revision FROM board WHERE id=?", (self.id,)).fetchone()[0]

    def create(self, db, req, person, now):
        operation = req["operation"]
        kind = {"note.create": "note", "status.set": "status", "reminder.create": "reminder"}[operation]
        due = expiry = recipient = None
        at = stamp(now)
        if kind == "status":
            db.execute("UPDATE notes SET archived_at=?, revision=revision+1 "
                       "WHERE board=? AND author=? AND kind='status' AND archived_at IS NULL",
                       (at, self.id, person))
            body, expiry = "Free to talk", stamp(now + timedelta(minutes=req["minutes"]))
        else:
            active = db.execute("SELECT count(*) FROM notes WHERE board=? AND kind=? "
                                "AND archived_at IS NULL AND (expires_at IS NULL OR expires_at>?)",
                                (self.id, kind, at)).fetchone()[0]
            if active >= (MAX_NOTES if kind == "note" else MAX_REMINDERS):
                return None, "board_full" if kind == "note" else "reminders_full"
            body = req["body"]
        if kind == "reminder":
            when = parse_utc(req["due_at"]) if "due_at" in req else now + timedelta(minutes=req["delay_minutes"])
            if not now < when <= now + timedelta(days=30):
                return None, "invalid_due_time"
            due, expiry = stamp(when), stamp(when + timedelta(days=1))
            if req["target"] == "self":
                recipient = person
            elif req["target"] == "partner":
                recipient = next(candidate for candidate in self.participants if candidate != person)
        note = str(uuid4())
        db.execute("INSERT INTO notes (board,id,revision,author,body,created_at,kind,due_at,expires_at,recipient) "
                   "VALUES (?,?,1,?,?,?,?,?,?,?)", (self.id, note, person, body, at, kind, due, expiry, recipient))
        return note, None

    def _apply(self, db, req, person):
        now = utcnow()
        at = stamp(now)
        operation, request_id = req["operation"], req["request_id"]
        if operation in ("note.create", "status.set", "reminder.create"):
            note, error = self.create(db, req, person, now)
            if error:
                return result(request_id, error=error)
        else:
            note = req["note_id"]
            row = db.execute("SELECT * FROM notes WHERE board=? AND id=? AND archived_at IS NULL "
                             "AND (expires_at IS NULL OR expires_at>?)", (self.id, note, at)).fetchone()
            if row is None:
                return result(request_id, error="note_not_pinned")
            if operation == "note.archive":
                if row["author"] != person:
                    return result(request_id, error="author_only")
                if row["revision"] != req["expected_revision"]:
                    return result(request_id, error="revision_conflict")
                db.execute("UPDATE notes SET archived_at=? WHERE id=?", (at, note))
                db.execute("DELETE FROM photos WHERE note=?", (note,))
            else:
                if row["kind"] == "reminder":
                    if row["recipient"] and row["recipient"] != person:
                        return result(request_id, error="reminder_for_other_home")
                    if row["due_at"] > at:
                        return result(request_id, error="reminder_not_due")
                added = db.execute("INSERT OR IGNORE INTO seen VALUES (?, ?, ?)", (note, person, at)).rowcount
                if not added:
                    return result(request_id, revision=self.revision(db), note_id=note)
            db.execute("UPDATE notes SET revision=revision+1 WHERE id=?", (note,))
        return result(request_id, revision=self.bump(db, at), note_id=note)
