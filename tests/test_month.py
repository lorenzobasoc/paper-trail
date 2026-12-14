import pytest

from conftest import card, fake

pytestmark = pytest.mark.anyio

REPLY = {"titolo": "Dicembre", "testo": "cene tardi", "osservazioni": [
    {"testo": "cena tardi", "motivo": "", "sessioni": [1, 2, 3]},
    {"testo": "troppo poche", "motivo": "", "sessioni": [1, 1, 2]},
    {"testo": "sessioni inventate", "motivo": "", "sessioni": [7, 8, 9]},
    "non un dict"]}


async def three_sessions(memory, clock):
    for i in range(3):
        memory.message("user", f"cena alle 23, giorno {i}")
        memory.close_current()
        await memory.process(fake(card()))
        clock.tick(days=1)


async def test_month_waits_for_the_month_to_end(memory, clock):
    await three_sessions(memory, clock)
    assert not await memory.process(fake({}))


async def test_month_card_and_observation(memory, clock):
    await three_sessions(memory, clock)
    clock.tick(days=40)
    assert await memory.process(fake(REPLY))
    assert [m["text"] for m in memory.memories()] == ["cena tardi"]
    assert memory.read("colf://memoria/mesi/2026-12")["testo"].startswith("Dicembre")
    assert not await memory.process(fake(REPLY))


async def test_three_failures_give_a_plain_month_card(memory, clock):
    await three_sessions(memory, clock)
    clock.tick(days=40)
    ask = fake(RuntimeError("giù"))
    for _ in range(3):
        await memory.process(ask)
    assert "Sport" in memory.read("colf://memoria/mesi/2026-12")["testo"] and memory.memories() == []
    assert not await memory.process(ask)


async def test_forgetting_redoes_the_month(memory, clock):
    await three_sessions(memory, clock)
    clock.tick(days=40)
    await memory.process(fake(REPLY))
    memory.purge(memory.hide([memory.search("giorno", where="messaggi")[0]["percorso"]]))
    assert memory.list_("colf://memoria/mesi") == [] and memory.memories() == []
    while await memory.process(fake({**REPLY, "osservazioni": []})):
        pass
    assert memory.list_("colf://memoria/mesi")
