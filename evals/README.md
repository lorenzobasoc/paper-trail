# Evals

30 invented conversations over three months (`dataset.json`) and 40 questions: 25 with an answer in the
conversations, 8 where the user changed their mind, 7 with no answer. `run.py` replays the conversations into a
fresh memory, lets the real model write the cards and memories, then asks each question with what the memory
retrieves, and once more with nothing.

```bash
uv run --group evals python evals/run.py --details /tmp/details.json
```

It makes about 115 model requests on your claude.ai subscription. Expected answers are matched as substrings, so
read the details file before trusting a low score. One request per question, without the chat's tool loop.

## Results

| measure | value | target |
|---|---|---|
| the right memory is retrieved | 100% | 90% |
| correct answer | 100% | 85% |
| changed decision: the current one is used | 100% | 95% |
| "I don't know" when it was never said | 100% | 95% |
| memories of things the user never said | 0 | 0 |
| correct answers without memory | 0/33 | |

Run on 2026-12-14 with `claude-sonnet-5-5`, effort low.

Read these as a smoke test, not as proof of quality: the set is small, the questions mostly reuse the words of the
conversations, and with 30 sessions nearly everything fits in the context. A harder set (synonyms, much more data,
forgetting across several turns) is what would show where word search stops being enough.
