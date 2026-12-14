def test_capped_with_57669_messages(memory):
    memory.message("user", "inizio")
    with memory.tx() as db:
        db.executemany("INSERT INTO entries(session_id, at, type, text) VALUES(1, ?, 'user', ?)",
                       [("2026-12-09T10:00:00+00:00", "cena " * 200)] * 57669)
    memory.message("user", "adesso")  # the turn being answered comes after them
    for i in range(200):
        memory.remember("preferenza", f"preferenza {i} " + "x" * 200, entries=[1])
    out = memory.context("cena", fresh=True)
    assert len(out) <= 5000 and "Ultimi messaggi:" in out


def test_old_and_current_values(memory, clock):
    e = memory.message("user", "sport")
    old = memory.remember("decisione", "palestra il lunedì", entries=[e])
    memory.remember("decisione", "palestra il giovedì", entries=[e], replaces=old)
    out = memory.context("palestra")
    assert "giovedì" in out and "lunedì" not in out


def test_empty(memory):
    assert memory.context("ciao") == ""


def test_current_message_not_repeated(memory):
    memory.message("user", "primo")
    memory.message("user", "adesso")
    out = memory.context("adesso", fresh=True)
    assert "primo" in out and "adesso" not in out


def test_recent_messages_only_when_fresh(memory):
    memory.message("user", "primo")
    memory.message("user", "adesso")
    assert memory.context("adesso") == ""


def test_html_is_escaped(memory):
    e = memory.message("user", "<script>")
    memory.remember("fatto", "<script>alert(1)</script>", entries=[e])
    page = memory.html()
    assert "<script>alert" not in page and "&lt;script&gt;alert" in page
