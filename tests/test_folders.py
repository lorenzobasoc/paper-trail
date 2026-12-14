import pytest


def test_plural_and_accents_match(memory):
    memory.message("user", "prenotate due cene a metà mese")
    for q in ("cena", "meta", "la cena di quando?"):
        assert memory.search(q), q


@pytest.mark.parametrize("q", ['"', "*", "-", "(", "a OR", "che cosa", "", "   ", 'x" OR text:*'])
def test_weird_input_never_fails(memory, q):
    memory.message("user", "testo qualunque")
    assert isinstance(memory.search(q), list)


def test_search_path_can_be_read_back(memory):
    memory.message("user", "il commercialista vuole l'estratto conto")
    hit = memory.search("commercialisti", where="messaggi")[0]
    assert hit["percorso"].startswith("colf://memoria/sessioni/2026-12/")
    assert "estratto conto" in memory.read(hit["percorso"])["testo"]


def test_long_conversation_is_paged(memory):
    for i in range(50):
        memory.message("user", f"messaggio {i}")
    path = memory.search("messaggio")[0]["percorso"].rsplit("/", 1)[0]
    first = memory.read(path)
    assert first["continua"] == 20 and "messaggio 0" in first["testo"]
    assert memory.read(path, first["continua"])["continua"] == 40


def test_bad_path(memory):
    for p in ("colf://memoria/ricordi/fatti/99", "colf://altro", "../etc/passwd"):
        with pytest.raises(ValueError):
            memory.read(p)


def test_root_lists_folders(memory):
    assert [x["percorso"].rstrip("/").split("/")[-1] for x in memory.list_()] == ["ricordi", "mesi", "sessioni"]


def test_memories_are_browsable_and_old_ones_flagged(memory):
    e = memory.message("user", "palestra")
    old = memory.remember("decisione", "palestra il lunedì", entries=[e])
    memory.remember("decisione", "palestra il giovedì", entries=[e], replaces=old)
    listed = memory.list_("colf://memoria/ricordi/decisioni")
    assert len(listed) == 2 and "giovedì" in listed[0]["titolo"]
    flags = {h["frammento"].split()[-1]: h.get("superato", False) for h in memory.search("palestra", where="ricordi")}
    assert flags == {"lunedì": True, "giovedì": False}
    assert "superato" in memory.read(f"colf://memoria/ricordi/decisioni/{old}")["testo"]


def test_search_by_date(memory, clock):
    memory.message("user", "bolletta di dicembre")
    clock.tick(days=40)
    memory.message("user", "bolletta di gennaio")
    found = memory.search("bolletta", since="2027-01-01", where="messaggi")
    assert len(found) == 1 and "gennaio" in found[0]["frammento"]
