from datetime import datetime, timedelta, timezone

import pytest

from paper_trail import Memory

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.t = NOW

    def __call__(self):
        return self.t

    def tick(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def memory(tmp_path, clock):
    return Memory(tmp_path / "m.sqlite", clock)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def card(**over):
    return {"titolo": "Sport", "di_cosa": "palestra", "importante": "", "in_sospeso": "",
            "approfondisci": "", "ricordi": [], **over}


def fake(*replies):
    async def ask(instructions, text, schema):
        ask.texts.append(text)
        reply = replies[min(len(ask.texts), len(replies)) - 1]
        if isinstance(reply, BaseException):
            raise reply
        return reply
    ask.texts = []
    return ask
