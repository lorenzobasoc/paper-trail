import os

from paper_trail import Memory


def states(memory):
    with memory.tx() as db:
        return [r["state"] for r in db.execute("SELECT state FROM sessions ORDER BY id")]


def test_file_is_private(memory, tmp_path):
    assert os.stat(tmp_path / "m.sqlite").st_mode & 0o777 == 0o600


def test_idle_session_is_closed_and_a_new_one_opens(memory, clock):
    assert memory.begin() is True
    memory.message("user", "ciao")
    clock.tick(minutes=29)
    assert memory.begin() is False
    clock.tick(minutes=31)
    assert memory.begin() is True
    assert states(memory) == ["pending", "open"]


def test_thirty_exchanges_close_the_session(memory):
    for i in range(30):
        memory.begin()
        memory.message("user", f"m{i}")
        memory.message("assistant", "ok")
    assert memory.begin() is True


def test_new_closes_current_and_turn_is_tracked(memory):
    first = memory.message("user", "a")
    assert memory.turn == first
    memory.close_current()
    assert states(memory) == ["pending"]


def test_reopening_keeps_data(tmp_path, clock):
    Memory(tmp_path / "m.sqlite", clock).message("user", "resta")
    with Memory(tmp_path / "m.sqlite", clock).tx() as db:
        assert db.execute("SELECT text FROM entries").fetchone()["text"] == "resta"
