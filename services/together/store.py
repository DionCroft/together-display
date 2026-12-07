"""Canonical board state. Publish only after this transaction commits."""
import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta
from uuid import uuid4

from .protocol import MAX_NOTES, MAX_SNAPSHOT, encode, result, stamp, utcnow, validate_request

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
            db.execute("INSERT OR IGNORE INTO board VALUES (?, 0, ?)", (self.id, stamp()))

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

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
        notes = []
        for row in db.execute("SELECT * FROM notes WHERE board=? AND archived_at IS NULL "
                              "ORDER BY created_at DESC, rowid DESC", (self.id,)):
            seen = dict.fromkeys(self.participants)
            seen.update((s["person"], s["seen_at"]) for s in db.execute(
                "SELECT person, seen_at FROM seen WHERE note=?", (row["id"],))
                        if s["person"] in seen)
            notes.append({"note_id": row["id"], "revision": row["revision"], "body": row["body"],
                          "author_id": row["author"], "created_at": row["created_at"],
                          "archived_at": None, "seen_at": seen})
        return {"schema_version": 1, "board_id": self.id, "revision": board["revision"],
                "generated_at": board["changed_at"], "notes": notes}

    def apply(self, req, principal, person):
        request_id = req.get("request_id")
        error = validate_request(req, principal, self.id)
        if error or person not in self.participants:
            return result(request_id, error=error or "unknown_participant")
        digest = hashlib.sha256(encode(req)).hexdigest()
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
            if reply["status"] == "accepted" and len(encode(self.snapshot(db))) > MAX_SNAPSHOT:
                db.execute("ROLLBACK TO operation")
                reply = result(request_id, error="snapshot_full")
            db.execute("RELEASE operation")
            db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?)",
                       (*scope, digest, encode(reply).decode("utf-8")))
            return reply

    def _apply(self, db, req, person):
        now = stamp()
        operation, request_id = req["operation"], req["request_id"]
        if operation == "note.create":
            active = db.execute("SELECT count(*) FROM notes WHERE board=? AND archived_at IS NULL",
                                (self.id,)).fetchone()[0]
            if active >= MAX_NOTES:
                return result(request_id, error="board_full")
            note = str(uuid4())
            db.execute("INSERT INTO notes VALUES (?, ?, 1, ?, ?, ?, NULL)",
                       (self.id, note, person, req["body"], now))
        else:
            note = req["note_id"]
            row = db.execute("SELECT * FROM notes WHERE board=? AND id=? AND archived_at IS NULL",
                             (self.id, note)).fetchone()
            if row is None:
                return result(request_id, error="note_not_pinned")
            if operation == "note.archive":
                if row["author"] != person:
                    return result(request_id, error="author_only")
                if row["revision"] != req["expected_revision"]:
                    return result(request_id, error="revision_conflict")
                db.execute("UPDATE notes SET archived_at=? WHERE id=?", (now, note))
            else:
                added = db.execute("INSERT OR IGNORE INTO seen VALUES (?, ?, ?)",
                                   (note, person, now)).rowcount
                if not added:
                    revision = db.execute("SELECT revision FROM board WHERE id=?", (self.id,)).fetchone()[0]
                    return result(request_id, revision=revision, note_id=note)
            db.execute("UPDATE notes SET revision=revision+1 WHERE id=?", (note,))
        db.execute("UPDATE board SET revision=revision+1, changed_at=? WHERE id=?", (now, self.id))
        revision = db.execute("SELECT revision FROM board WHERE id=?", (self.id,)).fetchone()[0]
        return result(request_id, revision=revision, note_id=note)
