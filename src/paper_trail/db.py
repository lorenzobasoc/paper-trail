"""The SQLite file: schema, transactions and the word index."""
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, started TEXT NOT NULL, last TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'open', attempts INTEGER NOT NULL DEFAULT 0,
  card_only INTEGER NOT NULL DEFAULT 0, sdk_ids TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions(id),
  at TEXT NOT NULL, type TEXT NOT NULL, text TEXT NOT NULL, outcome TEXT, hidden TEXT);
CREATE INDEX IF NOT EXISTS entries_session ON entries(session_id, id);
CREATE TABLE IF NOT EXISTS cards(id INTEGER PRIMARY KEY, type TEXT NOT NULL, period TEXT NOT NULL,
  session_id INTEGER REFERENCES sessions(id), title TEXT NOT NULL, text TEXT NOT NULL, hidden TEXT);
CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, type TEXT NOT NULL, text TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '', valid_from TEXT NOT NULL, valid_to TEXT,
  replaced_by INTEGER, hidden TEXT);
CREATE TABLE IF NOT EXISTS memory_sources(memory_id INTEGER NOT NULL, entry_id INTEGER, card_id INTEGER);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(text, kind UNINDEXED, ref UNINDEXED, at UNINDEXED,
  tokenize = "unicode61 remove_diacritics 2");
INSERT INTO search(search, rank) VALUES('secure-delete', 1);
"""


class Store:
    def __init__(self, path: Path, now: Callable[[], datetime],
                 tz: Callable[[], ZoneInfo] = lambda: ZoneInfo("UTC")):
        self.db_path, self.now, self.tz = Path(path), now, tz
        os.close(os.open(self.db_path, os.O_WRONLY | os.O_CREAT, 0o600))  # private from the first byte
        os.chmod(self.db_path, 0o600)
        self._lock, self._depth = threading.RLock(), 0
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        for pragma in ("journal_mode=WAL", "secure_delete=ON", "foreign_keys=ON"):
            self._db.execute(f"PRAGMA {pragma}")
        self._db.executescript(SCHEMA)
        self._db.commit()

    @contextmanager
    def tx(self):
        """One transaction, safe across threads; nested calls join the outer one."""
        with self._lock:
            self._depth += 1
            try:
                yield self._db
            except BaseException:
                if self._depth == 1:
                    self._db.rollback()
                raise
            else:
                if self._depth == 1:
                    self._db.commit()
            finally:
                self._depth -= 1

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _iso(self) -> str:
        return self.now().astimezone(timezone.utc).isoformat()

    def _local(self, iso: str) -> datetime:
        return datetime.fromisoformat(iso).astimezone(self.tz())

    def backup(self, force: bool = False) -> None:
        """One copy next to the file, at most once a day unless forced."""
        target = self.db_path.with_name(self.db_path.name + ".bak")
        with self._lock:
            with self.tx() as db:
                last = db.execute("SELECT value FROM meta WHERE key = 'backup_at'").fetchone()
                if not force and last and target.exists() and \
                        self.now() - datetime.fromisoformat(last["value"]) < timedelta(days=1):
                    return
                db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('backup_at', ?)", (self._iso(),))
            tmp = target.with_name(target.name + ".tmp")
            tmp.unlink(missing_ok=True)
            os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            copy = sqlite3.connect(tmp)
            try:
                self._db.backup(copy)
            finally:
                copy.close()
            os.replace(tmp, target)

    def index(self, db, kind: str, ref: int, text: str, at: str) -> None:
        db.execute("INSERT INTO search(text, kind, ref, at) VALUES(?, ?, ?, ?)", (text, kind, ref, at))

    def unindex(self, db, kind: str, ref: int) -> None:
        db.execute("DELETE FROM search WHERE kind = ? AND ref = ?", (kind, ref))
