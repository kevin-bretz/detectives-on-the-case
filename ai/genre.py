"""Extra: the genre compass. Which kind of mystery is the human writing? Their passages are scored on cue words per genre.
The partner leans into the leading genre, and the world answers when the story changes course."""
from __future__ import annotations

import math
import re

from . import style

GENRES = {
    "noir": {
        "cues": "rain cigarette smoke whiskey neon shadow shadows alley dame lies lied gutter bourbon trench city "
                "night cheap tired rotten",
        "tone": "hard-boiled and world-weary",
        "world": "Somewhere outside, it starts to rain.",
    },
    "cosy mystery": {
        "cues": "tea kettle biscuits scones vicar cat knitting village garden lovely dear cardigan jam cake "
                "teacup cosy toast neighbour flower",
        "tone": "warm, nosy and gently funny",
        "world": "Somewhere, a kettle begins to whistle.",
    },
    "gothic": {
        "cues": "candle candles portrait portraits curse cursed crypt chapel raven ghost ancient dread tomb "
                "moonlight shroud cold stone whispering mist grave",
        "tone": "brooding, haunted and old",
        "world": "Somewhere, a candle gutters and goes out.",
    },
    "pulp adventure": {
        "cues": "kicked punched explosion exploded fuse dynamite roared leapt jumped chase chased motorcycle "
                "rooftop knife knives swung grabbed ran fist treasure map",
        "tone": "breathless, loud and heroic",
        "world": "Somewhere, a fuse is lit.",
    },
    "police procedural": {
        "cues": "log logged exhibit forensics statement roster report filed procedure warrant timeline evidence "
                "secured photographed measured noted hours entry record",
        "tone": "precise, dry and by the book",
        "world": "Somewhere, a form is filed in triplicate.",
    },
    "comedy": {
        "cues": "tripped oops apologised sandwich pretzel banana ridiculous absurd silly awkward pants trousers "
                "sneezed hiccup clown wig duck embarrassed",
        "tone": "deadpan and absurd",
        "world": "Somewhere, a sad trombone plays.",
    },
}


class Compass:
    def __init__(self):
        self._cache: tuple[str, dict, bool] = ("", {}, False)
        self.leading: str | None = None

    @staticmethod
    def _by_cues(text: str) -> dict[str, float]:
        words = re.findall(r"[a-z]+", text.casefold())
        return {g: min(3.0, sum(w in spec["cues"].split() for w in words) / max(1, len(words)) * 20)
                for g, spec in GENRES.items()}

    def read(self, story: list[str]) -> dict[str, float]:
        """Shares per genre (adding up to 1) for the human's passages; empty before they have written."""
        text = " ".join(style.passages(story))
        if not text:
            return {}
        if self._cache[0] != text:
            cues = self._by_cues(text)
            scores = {g: 0.03 * cues[g] for g in GENRES}
            best, second = sorted(scores.values(), reverse=True)[:2]
            weights = {g: math.exp((s - best) / 0.05) for g, s in scores.items()}
            top = max(scores, key=scores.get)
            clear = best - second >= 0.06 or (best - second >= 0.03 and cues[top] > 0)
            self._cache = (text, {g: w / sum(weights.values()) for g, w in weights.items()}, clear)
        return self._cache[1]

    def lead(self, story: list[str]) -> str | None:
        """The genre the story leans to, once the human has written enough to tell."""
        shares = self.read(story)
        if not shares or len(" ".join(style.passages(story)).split()) < 15:
            return None
        return max(shares, key=shares.get) if self._cache[2] else None

    def mood(self, view: dict) -> str:
        """A note for the partner: lean into the genre the human is writing."""
        genre = self.lead(view.get("story_history", []))
        return (f"The detective's story reads like {genre}: {GENRES[genre]['tone']}. Let your own lines lean "
                "that way, without changing who you are.") if genre else ""

    def turn_of_the_story(self, view: dict) -> str | None:
        """The world's answer when the leading genre changes."""
        genre = self.lead(view.get("story_history", []))
        if genre and genre != self.leading:
            self.leading = genre
            return f"(Your story is turning into {genre}. {GENRES[genre]['world']})"
        return None
