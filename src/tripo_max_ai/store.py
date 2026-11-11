"""SQLite journals: atomic transitions, immutable candidates and application deduplication."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .domain import Feature, TRANSITIONS, WorkflowError, canonical, validate_metadata


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._connection() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS operations(
              id TEXT PRIMARY KEY, feature TEXT NOT NULL, stage TEXT NOT NULL,
              revision INTEGER NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS candidates(
              id TEXT PRIMARY KEY, operation_id TEXT NOT NULL REFERENCES operations(id),
              fingerprint TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL,
              UNIQUE(operation_id, fingerprint));
            CREATE TABLE IF NOT EXISTS applications(
              id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL REFERENCES candidates(id),
              dedupe_key TEXT NOT NULL UNIQUE, state TEXT NOT NULL, body TEXT NOT NULL, updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(
              seq INTEGER PRIMARY KEY AUTOINCREMENT, operation_id TEXT NOT NULL,
              kind TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL);
            PRAGMA user_version=1;
            """)

    @contextmanager
    def _connection(self, write=False):
        with self._lock:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            try:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

    @staticmethod
    def _event(db, operation_id, kind, body):
        db.execute("INSERT INTO events(operation_id,kind,body,created) VALUES(?,?,?,?)", (operation_id, kind, canonical(body), now()))

    def create(self, feature, body):
        feature = Feature(feature).value
        validate_metadata(body)
        op_id, timestamp = uid(), now()
        with self._connection(True) as db:
            db.execute("INSERT INTO operations VALUES(?,?,?,0,?,?,?)", (op_id, feature, "draft", canonical(body), timestamp, timestamp))
            self._event(db, op_id, "created", {"feature": feature})
        return self.get(op_id)

    @staticmethod
    def _operation(row):
        if row is None:
            raise WorkflowError("任务不存在")
        value = dict(row)
        value["body"] = json.loads(value["body"])
        return value

    def get(self, op_id):
        with self._connection() as db:
            return self._operation(db.execute("SELECT * FROM operations WHERE id=?", (op_id,)).fetchone())

    def list(self, limit=200):
        with self._connection() as db:
            return [self._operation(row) for row in db.execute("SELECT * FROM operations ORDER BY created DESC LIMIT ?", (max(1, min(int(limit), 1000)),))]

    def transition(self, op_id, stage, patch=None, expected_revision=None):
        validate_metadata(patch or {})
        with self._connection(True) as db:
            previous = self._operation(db.execute("SELECT * FROM operations WHERE id=?", (op_id,)).fetchone())
            if expected_revision is not None and previous["revision"] != expected_revision:
                raise WorkflowError("任务已被其它操作更新")
            if stage != previous["stage"] and stage not in TRANSITIONS[previous["stage"]]:
                raise WorkflowError("无效任务状态转换: " + previous["stage"] + " → " + stage)
            previous["body"].update(patch or {})
            db.execute("UPDATE operations SET stage=?,revision=revision+1,body=?,updated=? WHERE id=?", (stage, canonical(previous["body"]), now(), op_id))
            self._event(db, op_id, "stage", {"from": previous["stage"], "to": stage})
        return self.get(op_id)

    def add_candidate(self, op_id, fingerprint, body):
        validate_metadata(body)
        with self._connection(True) as db:
            existing = db.execute("SELECT * FROM candidates WHERE operation_id=? AND fingerprint=?", (op_id, fingerprint)).fetchone()
            if existing:
                return self._candidate(existing)
            self._operation(db.execute("SELECT * FROM operations WHERE id=?", (op_id,)).fetchone())
            candidate_id = uid()
            db.execute("INSERT INTO candidates VALUES(?,?,?,?,?)", (candidate_id, op_id, fingerprint, canonical(body), now()))
            self._event(db, op_id, "candidate", {"candidate_id": candidate_id})
            return self._candidate(db.execute("SELECT * FROM candidates WHERE id=?", (candidate_id,)).fetchone())

    @staticmethod
    def _candidate(row):
        if row is None:
            raise WorkflowError("候选不存在")
        value = dict(row)
        value["body"] = json.loads(value["body"])
        return value

    def candidate(self, candidate_id):
        with self._connection() as db:
            return self._candidate(db.execute("SELECT * FROM candidates WHERE id=?", (candidate_id,)).fetchone())

    def candidates(self, op_id):
        with self._connection() as db:
            return [self._candidate(r) for r in db.execute("SELECT * FROM candidates WHERE operation_id=? ORDER BY created", (op_id,))]

    def reserve_application(self, candidate_id, dedupe_key, body):
        validate_metadata(body)
        with self._connection(True) as db:
            found = db.execute("SELECT * FROM applications WHERE dedupe_key=?", (dedupe_key,)).fetchone()
            if found:
                return dict(found), False
            application_id = uid()
            db.execute("INSERT INTO applications VALUES(?,?,?,?,?,?)", (application_id, candidate_id, dedupe_key, "pending", canonical(body), now()))
            return dict(db.execute("SELECT * FROM applications WHERE id=?", (application_id,)).fetchone()), True

    def finish_application(self, application_id, state, body):
        if state not in {"applied", "failed", "needs_reconcile"}:
            raise WorkflowError("无效应用状态")
        validate_metadata(body)
        with self._connection(True) as db:
            row = db.execute("SELECT * FROM applications WHERE id=?", (application_id,)).fetchone()
            if row is None or row["state"] != "pending":
                raise WorkflowError("应用事务不存在或已经结束")
            db.execute("UPDATE applications SET state=?,body=?,updated=? WHERE id=?", (state, canonical(body), now(), application_id))

    def pending_applications(self):
        with self._connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM applications WHERE state IN ('pending','needs_reconcile')")]
