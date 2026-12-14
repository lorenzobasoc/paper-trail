"""The diary: sessions and what happened in them, word for word."""
import json
from datetime import datetime, timedelta

from paper_trail.db import Store

IDLE = timedelta(minutes=30)
MAX_EXCHANGES = 30


class Diary(Store):
    turn: int | None = None  # id of the last user entry

    def _open(self, db):
        return db.execute("SELECT * FROM sessions WHERE state = 'open' ORDER BY id DESC LIMIT 1").fetchone()

    def _new(self, db) -> int:
        now = self._iso()
        return db.execute("INSERT INTO sessions(started, last) VALUES(?, ?)", (now, now)).lastrowid

    def _idle(self, session) -> bool:
        return self.now() - datetime.fromisoformat(session["last"]) > IDLE

    def begin(self) -> bool:
        """Call before a turn. True when this turn starts a new session."""
        with self.tx() as db:
            session = self._open(db)
            if session:
                said = db.execute("SELECT count(*) FROM entries WHERE session_id = ? AND type = 'user'",
                                  (session["id"],)).fetchone()[0]
                if not self._idle(session) and said < MAX_EXCHANGES:
                    return False
                self.close_current()
            self._new(db)
            return True

    def close_current(self) -> None:
        with self.tx() as db:
            db.execute("UPDATE sessions SET state = 'pending' WHERE state = 'open'")

    def close_idle(self) -> None:
        with self.tx() as db:
            session = self._open(db)
            if session and self._idle(session):
                self.close_current()

    def _entry(self, type_: str, text: str, outcome: str | None = None) -> int:
        with self.tx() as db:
            session = self._open(db)
            session_id = session["id"] if session else self._new(db)
            now = self._iso()
            entry = db.execute("INSERT INTO entries(session_id, at, type, text, outcome) VALUES(?, ?, ?, ?, ?)",
                               (session_id, now, type_, text, outcome)).lastrowid
            db.execute("UPDATE sessions SET last = ? WHERE id = ?", (now, session_id))
            if type_ != "read":
                self.index(db, "entry", entry, text, now)
            return entry

    def message(self, role: str, text: str) -> int:
        if role not in ("user", "assistant"):
            raise ValueError(f"unknown role: {role}")
        entry = self._entry(role, text)
        if role == "user":
            self.turn = entry
        return entry

    def lookup(self, tool: str, args: dict) -> int:
        return self._entry("read", f"{tool} {json.dumps(args, ensure_ascii=False, default=str)}")

    def action(self, text: str, outcome: str) -> int:
        return self._entry("action", text, outcome)

    def set_outcome(self, entry_id: int, outcome: str) -> None:
        with self.tx() as db:
            db.execute("UPDATE entries SET outcome = ? WHERE id = ?", (outcome, entry_id))

    def add_sdk_session(self, sdk_id: str) -> None:
        with self.tx() as db:
            session = self._open(db)
            if not session:
                return
            ids = json.loads(session["sdk_ids"])
            if sdk_id not in ids:
                db.execute("UPDATE sessions SET sdk_ids = ? WHERE id = ?",
                           (json.dumps(ids + [sdk_id]), session["id"]))
