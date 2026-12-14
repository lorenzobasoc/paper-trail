import pytest


def test_needs_a_user_message(memory):
    said = memory.message("user", "odio il pesce")
    answer = memory.message("assistant", "forse ti piace il riso")
    assert memory.remember("preferenza", "odia il pesce", entries=[said])
    for entries in ([], [answer], [9999]):
        with pytest.raises(ValueError):
            memory.remember("preferenza", "ama il riso", entries=entries)


def test_replacing_keeps_history(memory, clock):
    e = memory.message("user", "corro il lunedì")
    old = memory.remember("decisione", "corre il lunedì", entries=[e])
    clock.tick(days=3)
    new = memory.remember("decisione", "corre il martedì", entries=[e], replaces=old)
    assert [m["id"] for m in memory.memories()] == [new]
    previous = memory.memories(valid_only=False)[1]
    assert previous["replaced_by"] == new and previous["valid_to"] == clock().isoformat()
    memory.unremember(new)
    assert [m["id"] for m in memory.memories()] == [old]


def test_cannot_replace_unknown_or_old(memory):
    e = memory.message("user", "x")
    with pytest.raises(ValueError):
        memory.remember("fatto", "y", entries=[e], replaces=42)


def test_observation_needs_three_sessions(memory):
    with pytest.raises(ValueError):
        memory.remember("osservazione", "cena tardi", cards=[1, 2])
