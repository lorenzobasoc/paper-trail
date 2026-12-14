"""The word search, and the virtual folders `colf://memoria/...` over the tables."""
import re
from datetime import date

from paper_trail.db import Store

ROOT = "colf://memoria/"
FOLDERS = {"decisione": "decisioni", "preferenza": "preferenze", "fatto": "fatti", "osservazione": "osservazioni"}
TYPE_OF = {folder: type_ for type_, folder in FOLDERS.items()}
WHERE = {"ricordi": "memory", "sessioni": "card", "messaggi": "entry"}
PAGE_ENTRIES, PAGE_CHARS = 20, 4000
STOPWORDS = frozenset("""
a ad ai al all alla alle allo anche che chi ci cio col come con cosa cui da dai dal dalla dalle dallo dei del dell
della delle dello di e ed era erano essere fa fatto gia gli ha hai hanno ho i il in io l la le lei li lo loro lui ma
mi mia mie miei mio ne nei nel nell nella nelle nello noi non o od per perche piu poi quale quali quando quanto
quella quelle quelli quello questa queste questi questo se sei si sia siamo sono sta sto su sua sue sui sul sull
sulla sulle sullo suo suoi ti tra tu tua tue tuo tuoi un una uno vi voi
già perché più è
""".split())


def fts_query(text: str) -> str:
    """Words joined by OR, each as a prefix without its last letter so that "cena" also finds "cene"."""
    terms = []
    for word in re.findall(r"\w+", str(text).lower()):
        if word in STOPWORDS or (len(word) < 2 and not word.isdigit()):
            continue
        cut = len(word) >= 4 and not word.isdigit()
        terms.append(f'"{word[:-1]}"*' if cut else f'"{word}"')
    return " OR ".join(dict.fromkeys(terms))


def _short(text: str, size: int = 80) -> str:
    text = " ".join(text.split())
    return text if len(text) <= size else text[:size - 1] + "…"


class Folders(Store):
    # --- paths ---
    def _day(self, iso: str) -> str:
        return self._local(iso).date().isoformat()

    def _session_path(self, db, session_id: int) -> str:
        started = db.execute("SELECT started FROM sessions WHERE id = ?", (session_id,)).fetchone()["started"]
        return f"{ROOT}sessioni/{self._day(started)[:7]}/{session_id}"

    def path(self, kind: str, ref: int) -> str:
        with self.tx() as db:
            if kind == "memory":
                type_ = db.execute("SELECT type FROM memories WHERE id = ?", (ref,)).fetchone()["type"]
                return f"{ROOT}ricordi/{FOLDERS[type_]}/{ref}"
            if kind == "entry":
                session = db.execute("SELECT session_id FROM entries WHERE id = ?", (ref,)).fetchone()["session_id"]
                return f"{self._session_path(db, session)}/messaggi/{ref}"
            card = db.execute("SELECT type, period, session_id FROM cards WHERE id = ?", (ref,)).fetchone()
            if card["type"] == "month":
                return f"{ROOT}mesi/{card['period']}"
            return self._session_path(db, card["session_id"])

    def _parts(self, path: str) -> list[str]:
        root = ROOT.rstrip("/")
        path = str(path).strip().rstrip("/")
        if path != root and not path.startswith(ROOT):
            raise ValueError(f"percorso non valido: {path}")
        return [p for p in path[len(root):].split("/") if p]

    def resolve(self, path: str) -> tuple[str, int]:
        """-> ("memory" | "entry" | "session" | "card", id); "card" is a month card."""
        parts = self._parts(path)
        with self.tx() as db:
            found = None
            match parts:
                case ["ricordi", folder, ref] if folder in TYPE_OF and ref.isdigit():
                    if db.execute("SELECT 1 FROM memories WHERE id = ? AND type = ? AND hidden IS NULL",
                                  (int(ref), TYPE_OF[folder])).fetchone():
                        found = ("memory", int(ref))
                case ["mesi", month]:
                    card = db.execute("SELECT id FROM cards WHERE type = 'month' AND period = ? AND hidden IS NULL",
                                      (month,)).fetchone()
                    found = ("card", card["id"]) if card else None
                case ["sessioni", _, ref, *rest] if ref.isdigit():
                    if db.execute("SELECT 1 FROM sessions WHERE id = ?", (int(ref),)).fetchone() and \
                            self._session_path(db, int(ref)) == ROOT + "/".join(parts[:3]):
                        match rest:
                            case [] | ["messaggi"]:
                                found = ("session", int(ref))
                            case ["messaggi", entry] if entry.isdigit():
                                if db.execute("SELECT 1 FROM entries WHERE id = ? AND session_id = ? "
                                              "AND hidden IS NULL", (int(entry), int(ref))).fetchone():
                                    found = ("entry", int(entry))
            if not found:
                raise ValueError(f"percorso non trovato: {path}")
            return found

    # --- search ---
    def search(self, text: str, since: str | None = None, until: str | None = None,
               where: str | None = None, limit: int = 10, offset: int = 0) -> list[dict]:
        query = fts_query(text)
        if not query:
            return []
        sql = ("SELECT kind, ref, at, snippet(search, 0, '', '', '…', 32) AS fragment FROM search "
               "WHERE search MATCH ?")
        args = [query]
        if where in WHERE:
            sql, args = sql + " AND kind = ?", args + [WHERE[where]]
        hits = []
        with self.tx() as db:
            for row in db.execute(sql + " ORDER BY bm25(search)", args):
                day = self._day(row["at"])
                if (since and day < since) or (until and day > until):
                    continue
                table = {"entry": "entries", "card": "cards", "memory": "memories"}[row["kind"]]
                item = db.execute(f"SELECT * FROM {table} WHERE id = ?", (row["ref"],)).fetchone()
                if not item or item["hidden"]:
                    continue
                if offset > 0:
                    offset -= 1
                    continue
                hit = {"percorso": self.path(row["kind"], row["ref"]), "data": day, "frammento": row["fragment"]}
                if row["kind"] == "memory" and item["valid_to"]:
                    hit["superato"] = True
                hits.append(hit)
                if len(hits) >= limit:
                    break
        return hits

    # --- folders ---
    def list_(self, path: str = ROOT) -> list[dict]:
        parts = self._parts(path or ROOT)

        def item(name, title, day=""):
            return {"percorso": ROOT + name, "titolo": title, "data": day}

        with self.tx() as db:
            match parts:
                case []:
                    return [item("ricordi/", "fatti, decisioni, preferenze, osservazioni"),
                            item("mesi/", "riassunti dei mesi"), item("sessioni/", "conversazioni, per mese")]
                case ["ricordi"]:
                    return [item(f"ricordi/{f}/", f) for f in TYPE_OF]
                case ["ricordi", folder] if folder in TYPE_OF:
                    rows = db.execute("SELECT * FROM memories WHERE type = ? AND hidden IS NULL ORDER BY id DESC",
                                      (TYPE_OF[folder],))
                    return [item(f"ricordi/{folder}/{m['id']}",
                                 _short(m["text"]) + (" (superato)" if m["valid_to"] else ""),
                                 self._day(m["valid_from"])) for m in rows]
                case ["mesi"]:
                    rows = db.execute("SELECT * FROM cards WHERE type = 'month' AND hidden IS NULL ORDER BY period DESC")
                    return [item(f"mesi/{c['period']}", c["title"], c["period"]) for c in rows]
                case ["sessioni", *month] if len(month) <= 1:
                    rows = db.execute(
                        "SELECT s.id, s.started, c.title, (SELECT text FROM entries e WHERE e.session_id = s.id AND "
                        "e.type = 'user' AND e.hidden IS NULL ORDER BY e.id LIMIT 1) AS first FROM sessions s "
                        "LEFT JOIN cards c ON c.session_id = s.id AND c.type = 'session' AND c.hidden IS NULL "
                        "ORDER BY s.id DESC").fetchall()
                    rows = [r for r in rows if r["title"] or r["first"]]
                    if not month:
                        months = dict.fromkeys(self._day(r["started"])[:7] for r in rows)
                        return [item(f"sessioni/{m}/", m, m) for m in months]
                    return [item(f"sessioni/{month[0]}/{r['id']}", _short(r["title"] or r["first"]),
                                 self._day(r["started"])) for r in rows if self._day(r["started"])[:7] == month[0]]
        kind, ref = self.resolve(path)
        if kind != "session":
            raise ValueError(f"non è una cartella: {path}")
        return [{"percorso": path.rstrip("/").removesuffix("/messaggi") + "/messaggi",
                 "titolo": "parole esatte", "data": ""}]

    def read(self, path: str, start: int = 0) -> dict:
        kind, ref = self.resolve(path)
        with self.tx() as db:
            if kind == "session" and str(path).rstrip("/").endswith("/messaggi"):
                return self._messages(db, path, ref, max(int(start or 0), 0))
            if kind == "session":
                base = self._session_path(db, ref)
                card = db.execute("SELECT title, text FROM cards WHERE session_id = ? AND type = 'session' "
                                  "AND hidden IS NULL", (ref,)).fetchone()
                head = f"{card['title']}\n\n{card['text']}" if card else "Scheda non ancora pronta."
                text = f"{head}\n\nMessaggi: {base}/messaggi"
            elif kind == "card":
                card = db.execute("SELECT title, text FROM cards WHERE id = ?", (ref,)).fetchone()
                text = f"{card['title']}\n\n{card['text']}"
            elif kind == "entry":
                e = db.execute("SELECT * FROM entries WHERE id = ?", (ref,)).fetchone()
                text = self._line(e)[:PAGE_CHARS]
            else:
                text = self._memory_text(db, ref)
        return {"percorso": path, "testo": text, "continua": None}

    def _line(self, entry) -> str:
        outcome = {"undone": " (annullato)", "error": " (fallito)"}.get(entry["outcome"], "")
        return f"{self._local(entry['at']):%Y-%m-%d %H:%M} {entry['type']}: {entry['text']}{outcome}"

    def _messages(self, db, path: str, session: int, start: int) -> dict:
        rows = db.execute("SELECT * FROM entries WHERE session_id = ? AND hidden IS NULL ORDER BY id "
                          "LIMIT ? OFFSET ?", (session, PAGE_ENTRIES + 1, start)).fetchall()
        lines, size = [], 0
        for row in rows[:PAGE_ENTRIES]:
            line = self._line(row)[:PAGE_CHARS]
            if lines and size + len(line) > PAGE_CHARS:
                break
            lines.append(line)
            size += len(line)
        more = start + len(lines) if len(rows) > len(lines) else None
        return {"percorso": path, "testo": "\n".join(lines), "continua": more}

    def _memory_text(self, db, ref: int) -> str:
        m = db.execute("SELECT * FROM memories WHERE id = ?", (ref,)).fetchone()
        lines = [f"{m['type']}: {m['text']}"]
        if m["reason"]:
            lines.append(f"motivo: {m['reason']}")
        lines.append(f"dal {self._day(m['valid_from'])}")
        if m["valid_to"]:
            lines.append(f"superato il {self._day(m['valid_to'])}, sostituito da {self.path('memory', m['replaced_by'])}")
        for source in db.execute("SELECT entry_id, card_id FROM memory_sources WHERE memory_id = ?", (ref,)).fetchall():
            kind, table = ("entry", "entries") if source["entry_id"] else ("card", "cards")
            origin = source["entry_id"] or source["card_id"]
            if db.execute(f"SELECT 1 FROM {table} WHERE id = ? AND hidden IS NULL", (origin,)).fetchone():
                lines.append(f"origine: {self.path(kind, origin)}")
        return "\n".join(lines)
