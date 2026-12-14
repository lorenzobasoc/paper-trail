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

Not run yet.
