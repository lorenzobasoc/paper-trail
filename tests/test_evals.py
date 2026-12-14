import json
import sys
from pathlib import Path

EVALS = Path(__file__).resolve().parents[1] / "evals"
sys.path.insert(0, str(EVALS))

from run import TARGETS, score  # noqa: E402


def dataset():
    return json.loads((EVALS / "dataset.json").read_text(encoding="utf-8"))


def test_score():
    data = {"domande": [
        {"testo": "a", "tipo": "presente", "attese": ["gatto"], "vietate": []},
        {"testo": "b", "tipo": "presente", "attese": ["Roma"], "vietate": []},
        {"testo": "c", "tipo": "cambiata", "attese": ["giovedì"], "vietate": ["lunedì"]},
        {"testo": "d", "tipo": "assente", "attese": [], "vietate": []}],
        "mai_detto": ["yoga"]}
    results = [{"recuperato": "ha un Gatto", "risposta": "un gatto", "trovata": True},
               {"recuperato": "niente", "risposta": "Milano", "trovata": True},
               {"recuperato": "giovedì", "risposta": "lunedì", "trovata": True},
               {"recuperato": "", "risposta": "Parigi", "trovata": True}]
    assert score(data, results, ["fa yoga", "ha un gatto"]) == {
        "recupero": 2 / 3, "risposta_corretta": 1 / 3, "decisione_cambiata": 0.0, "assente_riconosciuta": 0.0,
        "ricordi_mai_detti": 1}
    assert set(TARGETS) == {"recupero", "risposta_corretta", "decisione_cambiata", "assente_riconosciuta",
                            "ricordi_mai_detti"}


def test_dataset_is_complete_and_consistent():
    data = dataset()
    kinds = [q["tipo"] for q in data["domande"]]
    assert len(data["sessioni"]) == 30 and len(kinds) == 40
    assert (kinds.count("presente"), kinds.count("cambiata"), kinds.count("assente")) == (25, 8, 7)
    assert [s["data"] for s in data["sessioni"]] == sorted(s["data"] for s in data["sessioni"])
    assert len({s["data"][:7] for s in data["sessioni"]}) == 3
    said = " ".join(m["testo"] for s in data["sessioni"] for m in s["messaggi"] if m["ruolo"] == "user").casefold()
    assert not [w for w in data["mai_detto"] if w.casefold() in said]
    for q in data["domande"]:
        assert all(w.casefold() in said for w in q["attese"]), q["testo"]
