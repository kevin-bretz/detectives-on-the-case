"""The scenery: an agent that describes a room the first time the story walks in. The layout and the doors, every
thing in it the detective could look at closely, and who is there doing what. It must not make anything look like a
clue: what lies where is the engine's, found only by looking closely at the right thing. Without a model, or when its
description will not do, the room is described in plain lines."""
from __future__ import annotations

import json
import re

from game.case_generator import _words

from .agents import example
from .llm import LLMError

SYSTEM = """You describe one room of a museum at night, in a detective story, at the moment the detective first walks in. The reader will then decide what to look at more closely, so the description is a map of the room in words.
<rules>
- Present tense, without "I" or "you": the room, as it is. 90 to 140 words, in the mood of the room as given.
- Say how the room is laid out: its shape, what stands where, and where each door from DOORS is and which room it leads to.
- Work in every item from THINGS by name, in passing, each about as plainly as the others, so that no single one stands out. Add other furniture and objects if you like, but nothing that is not plainly ordinary.
- Nothing may look like a clue: no marks, stains, prints, scuffs, smells, hairs, threads, dropped belongings, open drawers, signs of a struggle or anything out of place.
- Say where each person from PEOPLE is and what they are doing, by name, in a few words. Do not describe their faces, hair, clothes or smell: that is told separately. Mention no one else.
- Name no room but this one and those in DOORS. Nobody's gender is known: use names or "they".
</rules>
Reply as JSON: {"description": "..."}"""
BANK = [
    example("ROOM: coin room\nWHAT IT IS LIKE: Glass trays of coins under brass lamps. A sign warns that the floor creaks.\n"
            "DOORS: west hall, map room\nTHINGS: the tray of Roman denarii, the brass weighing scales, the radiator, "
            "the visitor book on its stand\nPEOPLE: Ines (counting something under their breath)",
            '{"description": "A long, low room, lit only by the brass lamps that hang over the glass trays, so the coins '
            'glitter and everything else stays brown and dim. The tray of Roman denarii takes the middle of the floor. '
            'The brass weighing scales sit on a side table to the left, beside the visitor book on its stand. Under '
            'the far window the radiator ticks as it cools. The boards creak at every step, just as the sign promised. '
            'An arch at the near end opens back into the west hall, and a narrow door in the right-hand wall leads to '
            'the map room. Ines stands by the scales, counting something under their breath, and does not look up."}'),
    example("ROOM: boiler room\nWHAT IT IS LIKE: Pipes, heat and a single bulb. The boiler sighs like an old dog.\n"
            "DOORS: back stairs\nTHINGS: the coal chute, the fuse box, the pressure wheel of the boiler, the dust sheets"
            "\nPEOPLE: (nobody)",
            '{"description": "Heat meets the door like a hand. The room is small and square and mostly boiler: a black '
            'iron belly in the middle of the floor, the pressure wheel of the boiler at its side, sighing like an old '
            'dog under a single bulb. Pipes run up every wall and vanish into the ceiling. The coal chute gapes in '
            'the far corner, cold and black. The fuse box hangs by the door, its little window lit green. Dust sheets '
            'lie folded on a shelf above it. The only way in or out is the door back to the back stairs. Nobody is '
            'here, and the boiler does not care."}'),
]
CLUELIKE = re.compile(r"\b(?:foot ?prints?|prints?|stains?|smudges?|scuffs?|traces?|fingerprints?|torn|scraps?|clues?|"
                      r"evidence|hairs?|fibres?|threads?|perfume|scent|cologne|mud|muddy|wet|dropped|forgotten|"
                      r"out of place|disturbed|ajar|struggle|shards?|smears?|hanging open|left open|wide open|broken|forced|"
                      r"pried|prised|scratch\w*|bent|tampered|missing|fresh|recently|someone has)\b", re.I)
GENDERED = re.compile(r"\b(?:he|she|him|her|his|hers|himself|herself|man|woman)\b", re.I)


def _and(xs: list[str]) -> str:
    return ", ".join(xs[:-1]) + (" and " if len(xs) > 1 else "") + (xs[-1] if xs else "")


class Scenery:
    def __init__(self, llm=None):
        self.llm, self.rejected = llm, []

    def describe(self, place: str, base: str, doors: list[str], things: list[str], people: list[dict],
                 forbidden: list[str] = (), keep: str = "") -> str:
        """people: [{'name', 'doing'}]. forbidden: names, rooms and words that must not appear (unless the room's own
        description has them). keep: a sentence that must stay word for word (a hidden door's hint)."""
        text = ""
        if self.llm:
            who = ", ".join(f"{p['name']} ({p['doing']})" for p in people) or "(nobody)"
            user = (f"ROOM: {place}\nWHAT IT IS LIKE: {base}\nDOORS: {', '.join(doors)}\n"
                    f"THINGS: {', '.join(things)}\nPEOPLE: {who}")
            schema = {"type": "object", "required": ["description"], "properties": {"description": {"type": "string"}}}
            for _ in range(2):
                try:
                    said = " ".join(str(json.loads(self.llm.chat(SYSTEM, user, schema=schema, max_tokens=420,
                                                                 examples=[(e.input, e.output) for e in BANK]))
                                        .get("description", "")).split())
                except (LLMError, ValueError, TypeError, AttributeError):
                    break
                if self._fits(said, base, things, people, [*forbidden], doors + [place]):
                    text = said
                    break
                self.rejected.append(said)
        if not text:
            text = self._plain(base, doors, things, people)
        return (text + keep).strip()

    @staticmethod
    def _plain(base: str, doors: list[str], things: list[str], people: list[dict]) -> str:
        out = [base, f"Around the room: {_and(things)}."]
        if doors:
            out.append(f"Doors lead to {_and(['the ' + d for d in doors])}.")
        for p in people:
            out.append(f"{p['name']} is here" + (f", {p['doing']}." if p["doing"] else "."))
        return " ".join(out)

    @staticmethod
    def _fits(text: str, base: str, things: list[str], people: list[dict], forbidden: list[str],
              rooms: list[str]) -> bool:
        words = len(text.split())
        if not 60 <= words <= 190 or GENDERED.search(text):
            return False
        if any(m.group().casefold() not in base.casefold() for m in CLUELIKE.finditer(text)):
            return False
        said = {w.rstrip("s") for w in re.findall(r"[a-z]+", text.casefold())}
        if not all(len(_words(t) & said) >= min(2, len(_words(t))) for t in things):
            return False
        if not all(re.search(rf"\b{re.escape(p['name'])}\b", text) for p in people):
            return False
        allowed = {r.casefold() for r in rooms} | {p["name"].casefold() for p in people}
        return not any(re.search(rf"\b{re.escape(w)}\b", text, re.I) and w.casefold() not in allowed
                       and not re.search(rf"\b{re.escape(w)}\b", base, re.I) for w in forbidden)
