"""Forgetting, in two steps: hide at once (can be undone), then delete from the file for good."""
import json
import uuid

from paper_trail.folders import Folders


def _marks(ids) -> str:
    return ",".join("?" * len(ids))


class Forget(Folders):
    def _hide(self, db, table: str, batch: str, where: str, args: tuple) -> None:
        db.execute(f"UPDATE {table} SET hidden = ? WHERE hidden IS NULL AND {where}", (batch, *args))

    def hide(self, paths: list[str], since_entry: int | None = None) -> str:
        """Hide what the paths point at, older versions and origins included. `since_entry` also takes the
        current turn, which repeats what has to be forgotten."""
        batch = uuid.uuid4().hex
        with self.tx() as db:
            for kind, ref in [self.resolve(p) for p in paths]:  # all valid before anything changes
                if kind == "memory":
                    chain = [ref]
                    for memory in chain:  # grows while we walk it: every older version
                        chain += [r["id"] for r in
                                  db.execute("SELECT id FROM memories WHERE replaced_by = ?", (memory,))]
                    for memory in chain:
                        self._hide(db, "memories", batch, "id = ?", (memory,))
                        self._hide(db, "entries", batch,
                                   "id IN (SELECT entry_id FROM memory_sources WHERE memory_id = ?)", (memory,))
                elif kind == "session":
                    self._hide(db, "memories", batch,
                               "id IN (SELECT memory_id FROM memory_sources GROUP BY memory_id HAVING "
                               "sum(entry_id IS NULL OR entry_id NOT IN (SELECT id FROM entries WHERE session_id = ?)) = 0)",
                               (ref,))
                    self._hide(db, "entries", batch, "session_id = ?", (ref,))
                    self._hide(db, "cards", batch, "session_id = ?", (ref,))
                else:
                    self._hide(db, "entries" if kind == "entry" else "cards", batch, "id = ?", (ref,))
            if since_entry is not None:
                self._hide(db, "entries", batch, "id >= ?", (since_entry,))
        return batch

    def restore(self, batch: str) -> None:
        with self.tx() as db:
            for table in ("memories", "entries", "cards"):
                db.execute(f"UPDATE {table} SET hidden = NULL WHERE hidden = ?", (batch,))

    def purge(self, batch: str | None = None) -> list[str]:
        """Delete what is hidden (one batch, or everything). Returns the SDK session ids to delete too."""
        where, args = ("hidden = ?", (batch,)) if batch else ("hidden IS NOT NULL", ())
        with self._lock:
            with self.tx() as db:
                def hidden(table):
                    return [r["id"] for r in db.execute(f"SELECT id FROM {table} WHERE {where}", args)]

                memories, entries, cards = hidden("memories"), hidden("entries"), set(hidden("cards"))
                if not (memories or entries or cards):
                    return []
                sessions = {r["session_id"] for r in db.execute(
                    f"SELECT session_id FROM entries WHERE {where} UNION SELECT session_id FROM cards WHERE {where}",
                    args + args) if r["session_id"]}
                months = set()
                for session in sessions:
                    started = db.execute("SELECT started FROM sessions WHERE id = ?", (session,)).fetchone()["started"]
                    months.add(self._day(started)[:7])
                    cards |= {r["id"] for r in db.execute("SELECT id FROM cards WHERE session_id = ?", (session,))}
                for month in months:
                    cards |= {r["id"] for r in db.execute(
                        "SELECT id FROM cards WHERE type = 'month' AND period = ?", (month,))}
                    db.execute("DELETE FROM meta WHERE key = ?", (f"month:{month}",))
                if cards:  # observations drawn from a card that goes away go with it
                    memories += [r["memory_id"] for r in db.execute(
                        f"SELECT DISTINCT memory_id FROM memory_sources WHERE card_id IN ({_marks(cards)})", tuple(cards))]

                for memory in set(memories):
                    db.execute("UPDATE memories SET replaced_by = NULL WHERE replaced_by = ?", (memory,))
                    db.execute("DELETE FROM memory_sources WHERE memory_id = ?", (memory,))
                    db.execute("DELETE FROM memories WHERE id = ?", (memory,))
                    self.unindex(db, "memory", memory)
                for card in cards:
                    db.execute("DELETE FROM memory_sources WHERE card_id = ?", (card,))
                    db.execute("DELETE FROM cards WHERE id = ?", (card,))
                    self.unindex(db, "card", card)
                for entry in entries:
                    db.execute("DELETE FROM memory_sources WHERE entry_id = ?", (entry,))
                    db.execute("DELETE FROM entries WHERE id = ?", (entry,))
                    self.unindex(db, "entry", entry)

                sdk_ids = []
                for session in sessions:
                    row = db.execute("SELECT sdk_ids FROM sessions WHERE id = ?", (session,)).fetchone()
                    sdk_ids += json.loads(row["sdk_ids"])
                    db.execute("UPDATE sessions SET sdk_ids = '[]' WHERE id = ?", (session,))
                    db.execute("UPDATE sessions SET state = 'pending', card_only = 1, attempts = 0 "
                               "WHERE id = ? AND state = 'done'", (session,))
            # the deleted text must leave the file and its journal, not just the tables
            self._db.execute("VACUUM")
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.backup(force=True)
        return sdk_ids

    def recover(self) -> list[str]:
        """At startup: finish half-done deletions and close sessions left open."""
        gone = self.purge()
        self.close_idle()
        return gone
