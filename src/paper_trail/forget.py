"""Forgetting, in two steps: hide at once (can be undone), then delete from the file for good."""
import json
import uuid

from paper_trail.folders import Folders


def _marks(ids) -> str:
    return ",".join("?" * len(ids))


class Forget(Folders):
    def _hide(self, db, table: str, batch: str, where: str, args: tuple) -> None:
        db.execute(f"UPDATE {table} SET hidden = ? WHERE hidden IS NULL AND {where}", (batch, *args))

    def request_start(self, search_tool: str) -> int | None:
        """The message where the current request began. A request to forget can take several turns: the earlier
        ones that looked into memory and got a question back are part of it, and repeat what has to go."""
        start = self.turn
        with self.tx() as db:
            row = db.execute("SELECT session_id FROM entries WHERE id = ?", (start,)).fetchone()
            while row:
                previous = db.execute("SELECT id FROM entries WHERE session_id = ? AND type = 'user' AND id < ? "
                                      "ORDER BY id DESC LIMIT 1", (row["session_id"], start)).fetchone()
                if not previous:
                    break
                exchange = db.execute("SELECT type, text FROM entries WHERE session_id = ? AND id >= ? AND id < ?",
                                      (row["session_id"], previous["id"], start)).fetchall()
                searched = any(e["type"] == "read" and e["text"].startswith(search_tool) for e in exchange)
                if not (searched and any(e["type"] == "assistant" and "?" in e["text"] for e in exchange)):
                    break
                start = previous["id"]
        return start

    def _hide_memory(self, db, batch: str, ref: int) -> None:
        """A memory with its older versions and the messages they came from."""
        chain = [ref]
        for memory in chain:  # grows while we walk it: every older version
            chain += [r["id"] for r in db.execute("SELECT id FROM memories WHERE replaced_by = ?", (memory,))]
        for memory in chain:
            self._hide(db, "memories", batch, "id = ?", (memory,))
            self._hide(db, "entries", batch,
                       "id IN (SELECT entry_id FROM memory_sources WHERE memory_id = ?)", (memory,))

    def _hide_what_follows_from(self, db, batch: str) -> None:
        """Memories left without any visible origin, the replies to hidden messages, and the cards made from them."""
        while True:
            orphans = [r["id"] for r in db.execute(
                "SELECT m.id FROM memories m WHERE m.hidden IS NULL "
                "AND EXISTS (SELECT 1 FROM memory_sources s JOIN entries e ON e.id = s.entry_id "
                "            WHERE s.memory_id = m.id AND e.hidden = ?) "
                "AND NOT EXISTS (SELECT 1 FROM memory_sources s LEFT JOIN entries e ON e.id = s.entry_id "
                "                WHERE s.memory_id = m.id AND (s.entry_id IS NULL OR e.hidden IS NULL))", (batch,))]
            if not orphans:
                break
            for memory in orphans:
                self._hide_memory(db, batch, memory)
        for message in db.execute("SELECT id, session_id FROM entries WHERE hidden = ? AND type = 'user'",
                                  (batch,)).fetchall():
            self._hide(db, "entries", batch,
                       "session_id = ? AND type IN ('assistant', 'read') AND id > ? AND id < ifnull((SELECT min(id) "
                       "FROM entries WHERE session_id = ? AND type = 'user' AND id > ?), 9223372036854775807)",
                       (message["session_id"], message["id"], message["session_id"], message["id"]))
        self._hide(db, "cards", batch,
                   "session_id IN (SELECT session_id FROM entries WHERE hidden = ?)", (batch,))

    def hide(self, paths: list[str], since_entry: int | None = None) -> str:
        """Hide what the paths point at, older versions and origins included. `since_entry` also takes the
        current turn, which repeats what has to be forgotten."""
        batch = uuid.uuid4().hex
        with self.tx() as db:
            for kind, ref in [self.resolve(p) for p in paths]:  # all valid before anything changes
                if kind == "memory":
                    self._hide_memory(db, batch, ref)
                elif kind == "session":
                    self._hide(db, "entries", batch, "session_id = ?", (ref,))
                    self._hide(db, "cards", batch, "session_id = ?", (ref,))
                else:
                    self._hide(db, "entries" if kind == "entry" else "cards", batch, "id = ?", (ref,))
            self._hide_what_follows_from(db, batch)
            # after that: the current message may also be the origin of something to keep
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
