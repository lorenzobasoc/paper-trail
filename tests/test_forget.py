from paper_trail import Memory


def raw(tmp_path):
    return b"".join(p.read_bytes() for p in tmp_path.iterdir())


def test_forget_leaves_no_trace(memory, tmp_path):
    said = memory.message("user", "il mio colore è zafferano")
    memory.remember("fatto", "colore preferito zafferano", entries=[said])
    memory.add_sdk_session("s-1")
    memory.backup(force=True)
    memory.close_current()
    ask = memory.message("user", "dimentica lo zafferano")
    memory.lookup("memoria_cerca", {"testo": "zafferano"})
    hit = memory.search("zafferano", where="ricordi")[0]
    batch = memory.hide([hit["percorso"]], since_entry=ask)
    assert memory.search("zafferano") == [] and memory.memories() == []
    assert "s-1" in memory.purge(batch)
    assert b"zafferan" not in raw(tmp_path)


def test_restore_brings_everything_back(memory):
    said = memory.message("user", "amo il tè")
    memory.remember("preferenza", "ama il tè", entries=[said])
    batch = memory.hide([memory.search("tè", where="ricordi")[0]["percorso"]])
    memory.restore(batch)
    assert len(memory.memories()) == 1 and memory.search("tè")


def test_forgetting_a_value_takes_its_older_versions(memory, tmp_path):
    a = memory.message("user", "abito in via ornitorinco")
    old = memory.remember("fatto", "abita in via ornitorinco", entries=[a])
    b = memory.message("user", "ho traslocato in via tapiro")
    memory.remember("fatto", "abita in via tapiro", entries=[b], replaces=old)
    batch = memory.hide([memory.search("tapiro", where="ricordi")[0]["percorso"]])
    memory.purge(batch)
    assert b"ornitorinc" not in raw(tmp_path) and b"tapir" not in raw(tmp_path)


def test_forget_a_whole_session(memory, tmp_path):
    e = memory.message("user", "parliamo di ornitorinco")
    memory.remember("fatto", "studia l'ornitorinco", entries=[e])
    session = memory.search("ornitorinco", where="messaggi")[0]["percorso"].rsplit("/", 2)[0]
    memory.purge(memory.hide([session]))
    assert memory.memories() == [] and b"ornitorinc" not in raw(tmp_path)


def test_recover_completes_half_done_deletions(tmp_path, clock):
    m = Memory(tmp_path / "m.sqlite", clock)
    m.message("user", "segreto ornitorinco")
    m.hide([m.search("ornitorinco")[0]["percorso"]])
    m.close()
    Memory(tmp_path / "m.sqlite", clock).recover()
    assert b"ornitorinc" not in raw(tmp_path)


def test_backup_once_a_day(memory, tmp_path, clock):
    memory.message("user", "a")
    memory.backup()
    first = (tmp_path / "m.sqlite.bak").stat().st_mtime_ns
    memory.backup()
    assert (tmp_path / "m.sqlite.bak").stat().st_mtime_ns == first
    assert (tmp_path / "m.sqlite.bak").stat().st_mode & 0o777 == 0o600
    clock.tick(hours=25)
    memory.backup()
    assert (tmp_path / "m.sqlite.bak").stat().st_mtime_ns > first
