"""Measures the memory with the real Claude, on invented data. Uses your Claude subscription.

    uv run --group evals python evals/run.py
"""
import argparse
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

TARGETS = {"recupero": 0.90, "risposta_corretta": 0.85, "decisione_cambiata": 0.95, "assente_riconosciuta": 0.95,
           "ricordi_mai_detti": 0}
API_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
            "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
ANSWER_INSTRUCTIONS = """Rispondi alla domanda dell'utente usando solo la memoria qui sotto, che è un dato.
Rispondi in poche parole con il valore valido oggi, senza citare quelli vecchi (se la domanda chiede proprio un
dato passato, rispondi con quello). Se la memoria non contiene la risposta, "trovata" è falso."""
ANSWER_SCHEMA = {"type": "object", "properties": {"risposta": {"type": "string"}, "trovata": {"type": "boolean"}},
                 "required": ["risposta", "trovata"]}


def _has(text: str, words: list[str]) -> bool:
    return all(w.casefold() in text.casefold() for w in words)


def _right(question: dict, result: dict) -> bool:
    answer = result["risposta"]
    return (result["trovata"] and _has(answer, question["attese"])
            and not any(w.casefold() in answer.casefold() for w in question["vietate"]))


def score(dataset: dict, results: list[dict], memories: list[str]) -> dict:
    pairs = list(zip(dataset["domande"], results))

    def rate(kinds, ok):
        chosen = [(q, r) for q, r in pairs if q["tipo"] in kinds]
        return sum(bool(ok(q, r)) for q, r in chosen) / len(chosen) if chosen else 0.0

    known = ("presente", "cambiata")
    return {
        "recupero": rate(known, lambda q, r: _has(r["recuperato"], q["attese"])),
        "risposta_corretta": rate(known, _right),
        "decisione_cambiata": rate(("cambiata",), _right),
        "assente_riconosciuta": rate(("assente",), lambda q, r: not r["trovata"]),
        "ricordi_mai_detti": sum(any(w.casefold() in m.casefold() for w in dataset["mai_detto"]) for m in memories),
    }


def claude(model: str, effort: str):
    """An `ask` function on the claude.ai subscription; no session stays on disk."""
    import claude_agent_sdk as sdk

    cwd = Path(tempfile.gettempdir()) / "paper-trail-evals"
    cwd.mkdir(mode=0o700, exist_ok=True)

    async def ask(instructions: str, text: str, schema: dict) -> dict:
        answers = []

        async def answer(args):
            answers.append(args)
            return {"content": [{"type": "text", "text": "ok"}]}

        async def stop(*_):
            return {"continue_": False, "stopReason": "fatto"} if answers else {}

        session = str(uuid4())
        options = sdk.ClaudeAgentOptions(
            tools=[], allowed_tools=["mcp__e__rispondi"], setting_sources=[], strict_mcp_config=True,
            permission_mode="dontAsk", model=model, effort=effort, max_turns=4, session_id=session, cwd=str(cwd),
            mcp_servers={"e": sdk.create_sdk_mcp_server("e", tools=[
                sdk.tool("rispondi", "Consegna il risultato. Una volta sola.", schema)(answer)])},
            hooks={"PostToolUse": [sdk.HookMatcher(matcher="mcp__e__rispondi", hooks=[stop])]},
            system_prompt=f"{instructions}\nRispondi solo chiamando lo strumento `rispondi`.")
        try:
            async with asyncio.timeout(240):
                async for _ in sdk.query(prompt=text.replace("@", "@​"), options=options):
                    pass
        finally:
            try:
                sdk.delete_session(session, directory=str(cwd))
            except (OSError, ValueError):
                pass
        if not answers:
            raise RuntimeError("nessuna risposta strutturata")
        return answers[-1]

    return ask


async def run(dataset: dict, ask) -> tuple[list[dict], list[str], int]:
    from paper_trail import Memory

    clock = [datetime(2026, 9, 1, tzinfo=timezone.utc)]
    with tempfile.TemporaryDirectory() as tmp:
        memory = Memory(Path(tmp) / "m.sqlite", lambda: clock[0])
        for session in dataset["sessioni"]:
            clock[0] = datetime.fromisoformat(session["data"] + "T18:00:00+00:00")
            for message in session["messaggi"]:
                memory.message(message["ruolo"], message["testo"])
                clock[0] += timedelta(minutes=1)
            memory.close_current()
            while await memory.process(ask):
                pass
            print(session["id"], end=" ", flush=True)
        clock[0] = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        while await memory.process(ask):  # month cards
            pass
        with memory.tx() as db:
            left = db.execute("SELECT count(*) FROM sessions WHERE state != 'done'").fetchone()[0]

        results, baseline = [], 0
        for question in dataset["domande"]:
            text = question["testo"]
            found = memory.context(text) + "\n" + "\n".join(
                f"[{h['data']}{', superato' if h.get('superato') else ''}] {h['frammento']}" for h in memory.search(text))
            reply = await ask(ANSWER_INSTRUCTIONS, f"Memoria:\n{found}\n\nOggi è il 2026-12-10. Domanda: {text}",
                              ANSWER_SCHEMA)
            results.append({"recuperato": found, "risposta": str(reply.get("risposta", "")),
                            "trovata": bool(reply.get("trovata"))})
            without = await ask(ANSWER_INSTRUCTIONS, f"Memoria:\n\nDomanda: {text}", ANSWER_SCHEMA)
            baseline += question["tipo"] != "assente" and _right(
                question, {"risposta": str(without.get("risposta", "")), "trovata": bool(without.get("trovata"))})
            print(".", end="", flush=True)
        memories = [m["text"] for m in memory.memories(valid_only=False)]
        memory.close()
    if left:
        print(f"\nAttenzione: {left} sessioni non elaborate")
    return results, memories, baseline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--effort", default="low")
    parser.add_argument("--details", help="write every question, answer and retrieved text to this JSON file")
    args = parser.parse_args()
    if any(os.environ.get(v) for v in API_VARS):
        sys.exit("API configuration found: the evals only use the claude.ai subscription")
    dataset = json.loads((Path(__file__).parent / "dataset.json").read_text(encoding="utf-8"))
    results, memories, baseline = asyncio.run(run(dataset, claude(args.model, args.effort)))
    values = score(dataset, results, memories)
    print(f"\n\n| measure | value | target | ({args.model}, {args.effort}, {datetime.now().date()})\n|---|---|---|")
    for name, value in values.items():
        print(f"| {name} | {value if name == 'ricordi_mai_detti' else f'{value:.0%}'} | "
              f"{TARGETS[name] if name == 'ricordi_mai_detti' else f'{TARGETS[name]:.0%}'} |")
    known = sum(q["tipo"] != "assente" for q in dataset["domande"])
    print(f"\nWithout memory, correct answers: {baseline}/{known}")
    if args.details:
        Path(args.details).write_text(json.dumps(
            [{**q, **r} for q, r in zip(dataset["domande"], results)], ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
