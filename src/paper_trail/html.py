"""The memories as one self-contained page. Every stored text is escaped."""
from html import escape

from paper_trail.folders import FOLDERS, Folders

STYLE = ("body{font-family:system-ui,sans-serif;max-width:40rem;margin:2rem auto;padding:0 1rem;line-height:1.5}"
         "li{margin-bottom:1rem}small{color:#666;display:block}")


class Html(Folders):
    def html(self) -> str:
        parts = ["<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>",
                 f"<title>Ricordi</title><style>{STYLE}</style><h1>Ricordi</h1>"]
        with self.tx() as db:
            for type_, folder in FOLDERS.items():
                rows = db.execute("SELECT * FROM memories WHERE type = ? AND valid_to IS NULL AND hidden IS NULL "
                                  "ORDER BY id DESC", (type_,)).fetchall()
                if not rows:
                    continue
                parts.append(f"<h2>{folder.capitalize()}</h2><ul>")
                for memory in rows:
                    parts.append(f"<li>{escape(memory['text'])}<small>dal {self._day(memory['valid_from'])}")
                    if memory["reason"]:
                        parts.append(f" · motivo: {escape(memory['reason'])}")
                    parts.append("</small>")
                    for origin in db.execute(
                            "SELECT e.at, e.text FROM memory_sources s JOIN entries e ON e.id = s.entry_id "
                            "WHERE s.memory_id = ? AND e.hidden IS NULL "
                            "UNION ALL SELECT c.period, c.title FROM memory_sources s JOIN cards c ON c.id = s.card_id "
                            "WHERE s.memory_id = ? AND c.hidden IS NULL", (memory["id"], memory["id"])):
                        parts.append(f"<small>origine ({escape(origin[0][:10])}): {escape(origin[1][:300])}</small>")
                    older = memory["id"]
                    while previous := db.execute("SELECT * FROM memories WHERE replaced_by = ? AND hidden IS NULL",
                                                 (older,)).fetchone():
                        parts.append(f"<small>prima ({self._day(previous['valid_from'])} – "
                                     f"{self._day(previous['valid_to'])}): {escape(previous['text'])}</small>")
                        older = previous["id"]
                    parts.append("</li>")
                parts.append("</ul>")
        if len(parts) == 2:
            parts.append("<p>Ancora nessun ricordo.</p>")
        return "".join(parts)
