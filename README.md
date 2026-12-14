# paper-trail

Long-term memory for a personal assistant, in one SQLite file. It runs inside the assistant's process: no server, no
embeddings, no runtime dependency. Built for [colf](https://github.com/lorenzobasoc/colf), but it knows nothing about
it: the model is a function you pass in.

## What it keeps

| Level | Content | Written by |
|---|---|---|
| diary | messages, reads and actions, word for word | your code, every turn |
| cards | what a conversation, or a month, was about | the model, when it is over |
| memories | one decision, preference, fact or observation per row, with the time it was true | the model or the user |

A memory is accepted only if it comes from something the user said (an observation: seen in three conversations).
When the user changes their mind the old one is kept and marked as superseded. Forgetting hides at once, can be
undone, then deletes the text from the file, the index, the journal and the backup.

## Use

```python
memory = Memory(Path("memory.sqlite"), now=lambda: datetime.now(timezone.utc))
memory.recover()                      # at startup
memory.begin()                        # before a turn: True when a new conversation starts
memory.message("user", "I don't eat fish")
memory.context("what can I cook?")    # at most 5,000 characters for the prompt
await memory.process(ask)             # when idle: ask(instructions, text, schema) -> dict
memory.search("fish")                 # also list_(), read(path), hide/restore/purge, html()
```

Memories and prompts are in Italian.

## Limits

- Word search only (FTS5, prefix match): a synonym is not found.
- One user, one file. The backup sits on the same disk.
- Forgetting reaches what the given paths point at: a mention nobody searched for can stay in the diary.

## Development

```bash
uv run pytest
```

Tests use no network and a fake model. The measurements with a real model are in [evals](evals/README.md).
