import asyncio

import pytest

from conftest import card, fake

pytestmark = pytest.mark.anyio


def closed(memory, text="vado in palestra il giovedì"):
    e = memory.message("user", text)
    memory.add_sdk_session("s-1")
    memory.close_current()
    return e


def item(entry, **over):
    return {"tipo": "decisione", "testo": "palestra il giovedì", "motivo": "", "azione": "nuovo",
            "sostituisce": None, "origini": [entry], **over}


async def test_card_memory_and_sdk_cleanup(memory):
    e = closed(memory)
    gone = []
    assert await memory.process(fake(card(ricordi=[item(e)])), gone.append)
    assert gone == ["s-1"] and memory.memories()[0]["text"] == "palestra il giovedì"
    assert "palestra" in memory.context("palestra")
    assert not await memory.process(fake(card()))


async def test_bad_items_are_dropped(memory):
    e = closed(memory)
    bad = [item(999), item(e, tipo="altro"), item(e, azione="sostituisce", sostituisce=77), item(e, azione="niente"),
           item(e, origini="x"), "non un dict", {}]
    assert await memory.process(fake(card(ricordi=bad)))
    assert memory.memories() == []


async def test_origins_from_another_session_are_dropped(memory):
    other = closed(memory, "altra cosa")
    await memory.process(fake(card()))
    closed(memory)
    await memory.process(fake(card(ricordi=[item(other)])))
    assert memory.memories() == []


async def test_replaces_a_memory_it_was_shown(memory):
    first = closed(memory, "palestra il lunedì")
    await memory.process(fake(card(ricordi=[item(first, testo="palestra il lunedì")])))
    old = memory.memories()[0]["id"]
    second = closed(memory, "la palestra ora è il giovedì")
    ask = fake(card(ricordi=[item(second, azione="sostituisce", sostituisce=old)]))
    await memory.process(ask)
    assert f"#{old}" in ask.texts[0]
    assert [m["text"] for m in memory.memories()] == ["palestra il giovedì"]


async def test_interrupted_stays_pending(memory):
    closed(memory)
    with pytest.raises(asyncio.CancelledError):
        await memory.process(fake(asyncio.CancelledError()))
    with memory.tx() as db:
        row = db.execute("SELECT state, attempts FROM sessions").fetchone()
        assert (row["state"], row["attempts"]) == ("pending", 0)
        assert db.execute("SELECT count(*) FROM cards").fetchone()[0] == 0


async def test_three_failures_give_a_plain_card(memory):
    closed(memory)
    ask = fake(RuntimeError("giù"), {"ricordi": []}, "testo")
    for _ in range(3):
        await memory.process(ask)
    assert memory.memories() == [] and "palestra" in memory.context("x")
    assert not await memory.process(ask)


async def test_actions_are_listed_in_the_card(memory):
    memory.message("user", "cena 20 euro")
    action = memory.action("💸 cena 20 €", "written")
    memory.set_outcome(action, "undone")
    memory.close_current()
    await memory.process(fake(card()))
    assert "cena 20 € (annullato)" in memory.read(memory.search("cena", where="sessioni")[0]["percorso"])["testo"]


async def test_session_without_user_messages_needs_no_model(memory):
    memory.message("assistant", "ciao")
    memory.close_current()
    ask = fake(card())
    assert await memory.process(ask) and ask.texts == []
    assert not await memory.process(ask)


async def test_forgotten_session_is_rewritten_without_new_memories(memory):
    e = memory.message("user", "palestra e ornitorinco")
    keep = memory.message("user", "nuoto il sabato")
    memory.close_current()
    await memory.process(fake(card(ricordi=[item(keep)])))
    memory.purge(memory.hide([memory.search("ornitorinco", where="messaggi")[0]["percorso"]]))
    await memory.process(fake(card(titolo="Nuoto", ricordi=[item(keep, testo="doppione")])))
    assert [m["text"] for m in memory.memories()] == ["palestra il giovedì"] and e
    assert memory.search("nuoto", where="sessioni")
