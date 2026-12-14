"""Memories: one fact per row, with the time it was true and where it came from."""
from paper_trail.db import Store

TYPES = ("decisione", "preferenza", "fatto", "osservazione")
MIN_SESSIONS = 3  # an observation must be seen in at least this many sessions


class Memories(Store):
    def remember(self, type: str, text: str, reason: str = "", entries: list[int] = (),
                 cards: list[int] = (), replaces: int | None = None) -> int:
        text = str(text).strip()
        if type not in TYPES or not text:
            raise ValueError(f"ricordo non valido: {type!r}")
        with self.tx() as db:
            said = [e for e in entries
                    if db.execute("SELECT 1 FROM entries WHERE id = ? AND type = 'user'", (e,)).fetchone()]
            if type != "osservazione" and not said:
                raise ValueError("serve almeno un messaggio dell'utente come origine")
            if type == "osservazione":
                seen = {row["session_id"] for c in cards for row in db.execute(
                    "SELECT session_id FROM cards WHERE id = ? AND type = 'session'", (c,))}
                if len(seen) < MIN_SESSIONS:
                    raise ValueError(f"un'osservazione richiede almeno {MIN_SESSIONS} sessioni")
            if replaces is not None and not db.execute(
                    "SELECT 1 FROM memories WHERE id = ? AND valid_to IS NULL AND hidden IS NULL", (replaces,)).fetchone():
                raise ValueError(f"ricordo da sostituire non valido: {replaces}")
            now = self._iso()
            memory = db.execute("INSERT INTO memories(type, text, reason, valid_from) VALUES(?, ?, ?, ?)",
                                (type, text, str(reason).strip(), now)).lastrowid
            db.executemany("INSERT INTO memory_sources(memory_id, entry_id, card_id) VALUES(?, ?, ?)",
                           [(memory, e, None) for e in entries] + [(memory, None, c) for c in cards])
            if replaces is not None:
                db.execute("UPDATE memories SET valid_to = ?, replaced_by = ? WHERE id = ?", (now, memory, replaces))
            self.index(db, "memory", memory, f"{text} {reason}".strip(), now)
            return memory

    def unremember(self, memory_id: int) -> None:
        with self.tx() as db:
            db.execute("UPDATE memories SET valid_to = NULL, replaced_by = NULL WHERE replaced_by = ?", (memory_id,))
            db.execute("DELETE FROM memory_sources WHERE memory_id = ?", (memory_id,))
            db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self.unindex(db, "memory", memory_id)

    def memories(self, valid_only: bool = True) -> list[dict]:
        where = "hidden IS NULL" + (" AND valid_to IS NULL" if valid_only else "")
        with self.tx() as db:
            return [dict(row) for row in db.execute(
                "SELECT id, type, text, reason, valid_from, valid_to, replaced_by FROM memories "
                f"WHERE {where} ORDER BY id DESC")]
