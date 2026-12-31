"""What the agents share. Mara, every suspect, the director of the night, the reader and the editor are separate
agents: each has its own role card and its own memory, which no other agent sees. Each builds its prompt for the
moment from modules (who it is, its rules, how it feels now, what it has heard tonight) and picks, from its own bank,
the worked examples that fit the moment. What everyone may know goes on the board: the night's public events."""
from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Example:
    input: str
    output: str
    tags: frozenset = frozenset()


def example(input: str, output: str, *tags: str) -> Example:
    return Example(input, output, frozenset(tags))


def pick(bank: list[Example], wanted: set[str], k: int = 3, rng: random.Random | None = None) -> list[tuple[str, str]]:
    """The k examples that share the most tags with the moment, ties broken at random, so the agent sees the cases
    closest to its own and not always the same ones."""
    rng = rng or random.Random()
    ranked = sorted(bank, key=lambda e: (-len(e.tags & wanted), rng.random()))
    return [(e.input, e.output) for e in ranked[:k]]


def module(name: str, text: str) -> str:
    """One part of a prompt, in tags, or nothing when empty."""
    return f"<{name}>\n{text.strip()}\n</{name}>" if text and text.strip() else ""


def compose(*parts: str) -> str:
    return "\n\n".join(p for p in parts if p)


@dataclass
class Board:
    """The night's public events, in order: what every agent has heard by now."""
    news: list[str] = field(default_factory=list)

    def post(self, text: str) -> None:
        self.news.append(text)

    def recent(self, n: int = 4) -> str:
        return "\n".join(f"- {x}" for x in self.news[-n:])
