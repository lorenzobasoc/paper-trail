"""Forgetting and replacing, as found by the final review."""
import pytest

from conftest import card, fake


def raw(tmp_path):
    return b"".join(p.read_bytes() for p in tmp_path.iterdir())


def forget_path(memory, text):
    return memory.search(text, where="ricordi")[0]["percorso"]


def test_forgetting_after_a_question_takes_the_whole_dialogue(memory, tmp_path):
    said = memory.message("user", "non mangio pesce")
    memory.message("assistant", "ok, niente pesce")
    memory.remember("preferenza", "non mangia pesce", entries=[said])
    memory.close_current()
    memory.message("user", "dimentica la cosa del pesce")
    memory.lookup("memoria_cerca", {})
    memory.message("assistant", "Vuoi dire 'non mangia pesce'?")
    memory.message("user", "sì")
    memory.purge(memory.hide([forget_path(memory, "pesce")], since_entry=memory.request_start("memoria_cerca")))
    assert b"pesce" not in raw(tmp_path)


def test_an_earlier_exchange_is_not_part_of_the_request(memory):
    memory.message("user", "quanto ho speso?")
    memory.message("assistant", "Di quale mese?")          # a question, but no memory search
    memory.message("user", "cosa sai del commercialista?")
    memory.lookup("memoria_cerca", {})
    memory.message("assistant", "Si chiama Ferri.")        # a search, but no question back
    turn = memory.message("user", "dimentica il pesce")
    assert memory.request_start("memoria_cerca") == turn


def test_forgetting_a_message_takes_the_memory_made_from_it(memory):
    said = memory.message("user", "soffro di ernia")
    memory.remember("fatto", "ha un'ernia", entries=[said])
    memory.purge(memory.hide([memory.search("ernia", where="messaggi")[0]["percorso"]]))
    assert memory.memories() == []


def test_a_memory_with_another_origin_survives(memory):
    a = memory.message("user", "soffro di ernia")
    b = memory.message("user", "l'ernia mi dà fastidio")
    memory.remember("fatto", "ha un'ernia", entries=[a, b])
    memory.purge(memory.hide([memory.path("entry", a)]))
    assert len(memory.memories()) == 1


def test_a_memory_saved_in_the_same_message_survives(memory):
    old = memory.message("user", "ho un criceto")
    memory.remember("fatto", "ha un criceto", entries=[old])
    now = memory.message("user", "dimentica il criceto e ricorda che ho un gatto")
    path = forget_path(memory, "criceto")
    memory.remember("fatto", "ha un gatto", entries=[now])
    memory.purge(memory.hide([path], since_entry=now))
    assert [m["text"] for m in memory.memories()] == ["ha un gatto"]


@pytest.mark.anyio
async def test_cards_with_forgotten_messages_disappear_at_once(memory):
    memory.message("user", "parliamo di ornitorinco")
    memory.close_current()
    await memory.process(fake(card(titolo="Ornitorinco", di_cosa="ornitorinco")))
    batch = memory.hide([memory.search("ornitorinco", where="messaggi")[0]["percorso"]])
    assert "rnitorinco" not in memory.context("ornitorinco") and memory.search("ornitorinco") == []
    memory.restore(batch)
    assert "rnitorinco" in memory.context("ornitorinco")


def test_search_can_be_paged_to_the_end(memory):
    for i in range(25):
        memory.message("user", f"pesce numero {i}")
    pages = [memory.search("pesce", offset=o) for o in (0, 10, 20)]
    assert [len(p) for p in pages] == [10, 10, 5]
    assert len({h["percorso"] for p in pages for h in p}) == 25


@pytest.mark.anyio
async def test_preferences_and_decisions_are_shown_even_without_shared_words(memory):
    said = memory.message("user", "sono vegetariano")
    old = memory.remember("preferenza", "è vegetariano", entries=[said])
    decided = memory.remember("decisione", "cucina senza prosciutto", entries=[said])
    memory.close_current()
    memory.message("user", "da oggi torno alla bistecca")
    memory.close_current()
    await memory.process(fake(card()))
    ask = fake(card())
    await memory.process(ask)
    assert f"#{old}" in ask.texts[0] and f"#{decided}" in ask.texts[0]
